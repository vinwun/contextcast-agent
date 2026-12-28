"""Push-to-talk loop: the key starts a capture, releasing it turns the capture into a clip."""

import logging
import queue
import shutil
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from ctxcast import cleanup
from ctxcast.config import Config
from ctxcast.recording import clip, frames, screen, sound, speech
from ctxcast.recording.audio import AudioRecorder, align, write_wav
from ctxcast.recording.hotkey import Hotkey, usage
from ctxcast.recording.transcribe import Transcriber
from ctxcast.session import Lease

log = logging.getLogger(__name__)

# Measured ddagrab start-up; used only if ffmpeg reports no progress to estimate it from.
FALLBACK_VIDEO_DELAY = 0.6


@dataclass
class RawClip:
    folder: Path
    pressed_at: float
    released_at: float
    audio: np.ndarray
    audio_start: float | None
    video_start: float | None
    monitor: screen.Monitor
    cursor: list[clip.CursorSample]  # perf_counter times, desktop pixels


class Capture:
    """Audio, screen and cursor of one key press, all on the perf_counter clock."""

    def __init__(
        self,
        folder: Path,
        pressed_at: float,
        monitor: screen.Monitor,
        config: Config,
        encoder: list[str],
        cursor: Callable[[], clip.Point | None],
    ) -> None:
        self.folder = folder
        self.pressed_at = pressed_at
        self._monitor = monitor
        self._audio = AudioRecorder()
        self._screen = screen.ScreenRecorder(
            folder / "screen.mp4", monitor, config.video_fps, config.video_max_px, encoder
        )
        self._cursor = cursor
        self._interval = 1 / config.video_fps
        self._samples: list[clip.CursorSample] = []
        self._stop = threading.Event()
        self._sampler = threading.Thread(target=self._sample_cursor, daemon=True)

    def start(self) -> None:
        self._screen.start()  # slowest to start, so first
        self._audio.start()
        self._sampler.start()

    def stop(self, released_at: float) -> RawClip:
        self._stop.set()
        audio = self._audio.stop()
        self._screen.stop()
        self._sampler.join()
        return RawClip(
            self.folder,
            self.pressed_at,
            released_at,
            audio,
            self._audio.started_at,
            self._screen.started_at,
            self._monitor,
            self._samples,
        )

    def _sample_cursor(self) -> None:
        while not self._stop.is_set():
            self._samples.append((time.perf_counter(), self._cursor()))
            self._stop.wait(self._interval)


class Recorder:
    def __init__(self, config: Config, project_dir: Path, deliver: Callable[[str], None]) -> None:
        self._config = config
        self._project = project_dir
        self._data_dir = project_dir / config.data_dir
        self._deliver = deliver
        # language of the last clip, for the voice of the announcements
        self._language = config.language if config.language != "auto" else "en"

    def run(self, lease: Lease) -> None:
        """Record clips until Ctrl+C or until ``lease`` is lost."""
        from ctxcast.recording import win32

        win32.set_dpi_aware()
        config = self._config
        events: queue.Queue[tuple[str, float]] = queue.Queue()
        hotkey = Hotkey(
            config.hotkey,
            config.hotkey_mode,
            on_start=lambda: events.put(("start", time.perf_counter())),
            on_stop=lambda: events.put(("stop", time.perf_counter())),
        )
        log.info("loading whisper model %s ...", config.whisper_model)
        self._transcriber = Transcriber(
            config.whisper_model, config.whisper_device, config.language
        )
        self._encoder = screen.pick_encoder()
        clip.ensure_data_dir(self._data_dir)
        cleanup.remember(self._project)
        # in every project, so in the background: start-up does not wait for it
        threading.Thread(target=self._clean, daemon=True).start()
        speaker = None
        if config.speech_volume:
            speaker = speech.Speaker(
                config.speech_engine,
                config.speech_voice,
                config.speech_volume,
                lambda: self._language,
                win32.system_speech,
                win32.play_blocking,
                win32.stop_playing,
            )
            speaker.start()
        hotkey.start()
        lease.ready()
        log.info("ready: %s", usage(config.hotkey, config.hotkey_mode))

        capture: Capture | None = None
        finishing: list[threading.Thread] = []
        with ThreadPoolExecutor(max_workers=1) as processing:
            try:
                while (reason := lease.lost()) is None:
                    try:
                        kind, at = events.get(timeout=0.5)
                    except queue.Empty:
                        continue
                    if kind == "start" and capture is None:
                        folder = clip.new_clip_dir(self._data_dir / "clips", datetime.now())
                        monitors = win32.monitors()  # each time: monitors can be plugged in
                        monitor = screen.monitor_at(monitors, win32.cursor_point())
                        if len(monitors) > 1:
                            log.info("recording monitor at %d,%d", monitor.left, monitor.top)
                        capture = Capture(
                            folder, at, monitor, config, self._encoder, win32.cursor_position
                        )
                        if speaker:
                            speaker.recording(True)
                        capture.start()
                        win32.play(sound.tone(*sound.START, config.sound_volume))
                    elif kind == "stop" and capture is not None:
                        # Finishing the video file takes a moment; the next press must not wait.
                        finisher = threading.Thread(
                            target=self._finish, args=(capture, at, processing), daemon=True
                        )
                        finisher.start()
                        finishing.append(finisher)
                        capture = None
                        win32.play(sound.tone(*sound.STOP, config.sound_volume))
                        if speaker:
                            speaker.recording(False)
                log.info("stopping: %s", reason)
            except KeyboardInterrupt:
                log.info("stopping")
            finally:
                hotkey.stop()
                if speaker:
                    speaker.close()
                if capture is not None:
                    shutil.rmtree(capture.stop(time.perf_counter()).folder, ignore_errors=True)
                for finisher in finishing:
                    finisher.join()
        lease.release()  # only after the last clip is delivered

    def _clean(self) -> None:
        try:
            log.info("old clips: %s", cleanup.clean())
        except Exception:
            log.exception("could not delete old clips")

    def _finish(self, capture: Capture, released_at: float, processing: ThreadPoolExecutor) -> None:
        raw = capture.stop(released_at)
        if (raw.released_at - raw.pressed_at) * 1000 < self._config.min_press_ms:
            shutil.rmtree(raw.folder, ignore_errors=True)
        else:
            processing.submit(self._process_safely, raw)

    def _process_safely(self, raw: RawClip) -> None:
        try:
            self._process(raw)
        except Exception:
            log.exception("clip %s failed, files kept for inspection", raw.folder.name)

    def _process(self, raw: RawClip) -> None:
        config, folder = self._config, raw.folder
        video = folder / "screen.mp4"
        width, height, duration = screen.probe(video)
        video_start = raw.video_start or raw.pressed_at + FALLBACK_VIDEO_DELAY
        audio_offset = (raw.audio_start or raw.pressed_at) - video_start

        language, segments = self._transcriber.transcribe(raw.audio)
        segments = clip.split_sentences(clip.shift(segments, audio_offset))
        if not segments:
            log.info("no speech in clip %s, discarded", folder.name)
            shutil.rmtree(folder, ignore_errors=True)
            return
        self._language = language or self._language

        wav = folder / "audio.wav"
        write_wav(wav, align(raw.audio, audio_offset))
        screen.mux(video, wav, folder / "clip.mp4")
        for leftover in (video, wav, video.with_suffix(".log")):
            leftover.unlink(missing_ok=True)

        screen_w, screen_h = raw.monitor.width, raw.monitor.height
        factor = clip.frame_scale((screen_w, screen_h), (width, height), config.frame_max_px)
        cursor = [(t - video_start, raw.monitor.relative(p)) for t, p in raw.cursor]
        times = clip.frame_times(duration, segments)
        shots = [(t, clip.frame_name(t)) for t in times]
        written = set(
            frames.prepared(folder / "clip.mp4", shots, folder / "frames", config.frame_max_px)
        )
        frame_list = [
            clip.Frame(t, name, clip.scale_point(clip.cursor_at(cursor, t), factor))
            for t, name in shots
            if name in written
        ]

        clip.write_transcript(folder, segments, language)
        clip.write_meta(
            folder,
            {
                "clip": folder.name,
                "duration": round(duration, 3),
                "fps": config.video_fps,
                "monitor": asdict(raw.monitor),
                "video": {"width": width, "height": height},
                "frame_scale": factor,
                "cursor_note": "screen pixels; null = hidden or not on this screen",
                "cursor": [[round(t, 3), *(p or (None, None))] for t, p in cursor],
            },
        )
        self._deliver(clip.build_message(folder, duration, segments, frame_list))
        log.info("clip %s ready: %.1f s, %d frames", folder.name, duration, len(frame_list))
