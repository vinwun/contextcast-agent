from ctxcast.recording.frames import Geometry, Region, range_times

# 2560x1600 monitor, video scaled to 1920x1200, prepared frames 1280x800
META = {
    "video": {"width": 1920, "height": 1200},
    "monitor": {"width": 2560, "height": 1600},
    "frame_scale": 0.5,
}


def test_range_times_include_both_ends() -> None:
    assert range_times(1.0, 1.5, 4) == [1.0, 1.25, 1.5]


def test_crop_in_frame_pixels_maps_to_video_pixels() -> None:
    geometry = Geometry.of(META, Region(100, 50, 200, 100))
    assert geometry.video_crop == (150, 75, 300, 150)
    assert geometry.filter(300, 150) == "crop=300:150:150:75,scale=300:150:flags=lanczos"


def test_crop_is_clamped_to_the_frame() -> None:
    geometry = Geometry.of(META, Region(1200, 700, 500, 500))
    assert geometry.region == Region(1200, 700, 80, 100)
    assert geometry.video_crop == (1800, 1050, 120, 150)


def test_output_size_native_scaled_and_reduced() -> None:
    whole = Geometry.of(META, None)
    assert whole.region == Region(0, 0, 1280, 800)
    assert whole.output_size(1280, None) == (1280, 800, False)  # like the prepared frames
    assert whole.output_size(1280, 1.5) == (1280, 800, True)  # more is in the video
    crop = Geometry.of(META, Region(0, 0, 100, 50))
    assert crop.output_size(1280, None) == (150, 75, False)  # the video's own resolution
    assert crop.output_size(1280, 4) == (400, 200, False)
    assert crop.output_size(300, 4) == (300, 150, True)
