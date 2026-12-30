# contextcast-agent

Cast context to your [Claude Code](https://code.claude.com) agent with voice and screen
recording: hold a key, talk through what you see, and keep testing.

While you test your own app, hold a hotkey, point at something on screen and describe
what is good, broken or should change. When you let go, the clip is turned into a
transcript with matching screenshots and sent to a running Claude Code session. That
session sorts your feedback, keeps a short status list and hands bigger tasks to background
agents that investigate or change the code, without you leaving the app you are testing.

## Requirements

- Windows 10 or 11
- a microphone
- [Claude Code](https://code.claude.com) 2.1.234 or newer
- Python 3.11 to 3.14 with [pipx](https://pipx.pypa.io)
- git
- [FFmpeg](https://ffmpeg.org) on the PATH, e.g. `winget install Gyan.FFmpeg`
- optional: an NVIDIA GPU for faster transcription

## Install

Speech is transcribed on your computer, many times faster with an NVIDIA GPU than on the
CPU. With an NVIDIA GPU, install ctxcast with the CUDA libraries (about 1 GB more):

```
pipx install "contextcast-agent[cuda] @ git+https://github.com/vinwun/contextcast-agent"
```

Without an NVIDIA GPU:

```
pipx install git+https://github.com/vinwun/contextcast-agent
```

Then add the `/ctxcast:*` commands to Claude Code and restart Claude Code:

```
ctxcast setup
```

The first start downloads the speech recognition model (1.6 GB).

## Use

1. Open Claude Code in your project and run `/ctxcast:triage`.
2. Test your app. **Hold Caps Lock**, talk about what you see, point with the mouse,
   let go. Clips arrive in the triage session. While ctxcast is running, the hotkey
   loses its usual function.
3. Keep `.ctxcast/STATUS.md` open next to your app instead of reading the chat. Clear
   tasks go to agents right away; questions wait there for you.
4. Say (or type) what should happen with an item, in your own words; examples are below.
5. `/ctxcast:stop` ends the recording; so does closing the session. Starting ctxcast in
   another session takes the recording over.

`/ctxcast:start` records without the triage: clips arrive in the chat and you work with
them yourself.

### The status list

| Section | Meaning | You can say, e.g. |
|---|---|---|
| 🔵 Applied for testing | in your project, uncommitted | "keep it", "not quite: …", "take it back", "drop it" |
| 🟢 Ready to test | an agent finished | "test 4", "test 4 and 5", "keep 4 without testing", "drop 4" |
| 🟡 Waiting for you | a question or decision | your answer |
| 🟠 In progress | an agent is working on it | more details, "stop 6", "not now" |
| 🟣 Not started | noted for later | "do 7 now" |
| ⚪ Done | kept, dropped or settled | |

Agents work in git worktrees (`.claude/worktrees/`), so your project only changes when you
test an item.

## Settings

Settings go in `~/.claude/ctxcast/config.toml` (all projects) or
`.ctxcast/config.toml` (one project, overrides the global file), for example:

```toml
hotkey_mode = "toggle"
announce_clips = true
agent_model_max = "fable"
```

| Setting | Default | |
|---|---|---|
| `hotkey` | `"caps_lock"` | also `scroll_lock`, `pause`, `insert`, `f1`–`f24`, a mouse side button: `mouse_back`, `mouse_forward`, or any key by its [key code](https://learn.microsoft.com/en-us/windows/win32/inputdev/virtual-key-codes) like `vk:0x7C` |
| `hotkey_mode` | `"hold"` | `"toggle"`: press to start, press again to stop |
| `min_press_ms` | `300` | shorter presses are ignored |
| `language` | `"auto"` | speech language like `"en"`, or detected per clip |
| `keep_clips_days` | `30` | older clips are deleted when recording starts; `0` keeps them |
| `sound_volume` | `30` | start and stop tones, `0` turns them off |
| `speech_volume` | `70` | spoken announcements from the triage, `0` turns them off |
| `speech_engine` | `"edge"` | Microsoft's online voices; `"system"`: only Windows' own voice |
| `speech_voice` | `""` | e.g. `"en-US-AriaNeural"`; empty: one for your language |
| `announce_clips` | `false` | announce what was noted from each clip |
| `announce_actions` | `false` | confirm test, keep, take back and drop |
| `announce_results` | `true` | an agent finished or has a question |
| `announce_problems` | `true` | something failed or needs you |
| `agent_model_min`, `agent_model_max` | `"sonnet"`, `"opus"` | models the triage picks from for agents: `haiku`, `sonnet`, `opus`, `fable` |
| `agent_effort_min`, `agent_effort_max` | `"medium"`, `"high"` | effort range: `low`, `medium`, `high`, `xhigh`, `max` |
| `max_agents` | `0` | agents at the same time, `0` = no limit |
| `commit_accepted` | `true` | `false`: kept items stay uncommitted and you commit them |
| `video_fps`, `video_max_px` | `30`, `1920` | recorded video |
| `frame_max_px` | `1280` | size of the screenshots Claude reads; larger ones cost more tokens |
| `whisper_model`, `whisper_device` | `"large-v3-turbo"`, `"auto"` | speech recognition; device `cuda` or `cpu` |
| `data_dir` | `".ctxcast"` | data folder in each project (global file only) |

## Privacy

- The monitor under the mouse is recorded in full, whatever is on it. Screenshots from
  your clips are read by Claude like any other file in your session.
- Speech is transcribed on your computer; the audio itself is not sent anywhere.
- With `speech_engine = "edge"`, the text of announcements goes to Microsoft's speech
  service. Use `"system"` or `speech_volume = 0` to avoid that.
- Clips stay on your computer, in `.ctxcast/clips/`, and are deleted after
  `keep_clips_days`.

## Tips

- **Hotkey and settings:** if Caps Lock gets in the way, for example in a game, choose another
  `hotkey`, a mouse side button (`mouse_forward`), or `hotkey_mode = "toggle"`. See
  [Settings](#settings) for everything else you can change.
- **Ignored files in worktrees:** agents start from a fresh checkout, without ignored
  files like `.env` or local data. List the ones they need in a
  [`.worktreeinclude`](https://code.claude.com/docs/en/worktrees#copy-gitignored-files-into-worktrees)
  file and Claude Code copies them in.
- **Long sessions:** run `/compact` in the triage during a quiet moment. Everything it
  needs is in `STATUS.md` and the item files.

## Files

- `.ctxcast/` in each project, ignored by git: `STATUS.md`, `items/` (notes and patches of
  each item), `clips/` (video, audio, transcript and screenshots), `config.toml`
- `~/.claude/ctxcast/`: global settings, the recorder's log, the list of projects
- `~/.claude/skills/ctxcast/`: the Claude Code plugin

## Update

```
pipx reinstall contextcast-agent
ctxcast setup
```

Then restart Claude Code.

## Uninstall

```
ctxcast uninstall
pipx uninstall contextcast-agent
```

`ctxcast uninstall` deletes all clips, the Claude Code plugin and ctxcast's settings, and
lists the `.ctxcast/` folders that are left; `ctxcast uninstall --data` deletes those too.

## License

[MIT](LICENSE)
