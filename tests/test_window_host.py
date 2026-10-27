import window_host


def test_auto_zoom_grows_with_the_screen():
    assert window_host.auto_zoom(1536) == 1.0      # 1920 x 1080 at 125 %
    assert window_host.auto_zoom(1920) == 1.1      # 1920 x 1080 at 100 %
    assert window_host.auto_zoom(2560) == 1.25     # 2560 x 1440 at 100 %


def test_zoom_is_saved_and_read_back():
    assert window_host.read_zoom() == "auto"       # nothing saved yet
    window_host.write_zoom(1.234)
    assert window_host.read_zoom() == 1.23
    window_host.write_zoom("auto")
    assert window_host.read_zoom() == "auto"


def test_a_broken_or_extreme_zoom_file_is_safe():
    window_host.zoom_path().write_text("not json", encoding="utf-8")
    assert window_host.read_zoom() == "auto"
    window_host.zoom_path().write_text('{"zoom": 40}', encoding="utf-8")
    assert window_host.read_zoom() == 3.0          # clamped
