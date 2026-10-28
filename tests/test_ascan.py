
import pytest

from core.ascan import (
    AScanData,
    AScanHeader,
    find_nearest_position,
    get_ascan_for_cell,
    get_index,
    index_ascan_file,
)


def _write_ascan(path, encoding="utf-8", gate_width=True, xs=(0.0, 6.0, 12.0), ys=(-6.0, 0.0, 6.0)):
    lines = ["// test file", "Velocity 5920 m/s", "Sample Rate 25,000,000 Hz",
             "Gate Start 1,000 ns", "Number of samples 100"]
    if gate_width:
        lines.append("Gate Width 3,960 ns")
    for y in ys:
        for x in xs:
            lines.append(f"X Position = {x}, Y Position = {y}")
            amps = [100.0 if i in (20, 60) else 2.0 for i in range(100)]
            amps[0] = x + 10 * y + 50  # tag the waveform with its position
            for k in range(0, 100, 20):
                lines.append(", ".join(f"{a:.1f}" for a in amps[k:k + 20]))
    data = "\r\n".join(lines) + "\r\n"
    if encoding == "utf-16-le":
        path.write_bytes(b"\xff\xfe" + data.encode("utf-16-le"))
    else:
        path.write_text(data, encoding=encoding)
    return path


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16-le"])
def test_index_and_read(tmp_path, encoding):
    f = _write_ascan(tmp_path / "a.txt", encoding)
    idx = index_ascan_file(str(f))
    assert idx.count == 9
    assert (0.0, -6.0) in idx.positions          # negative coordinates parse
    assert idx.header.velocity_mps == 5920
    a = get_ascan_for_cell(idx, "6.0", "12.0")    # row label -> Y, col label -> X
    assert (a.x_pos, a.y_pos) == (12.0, 6.0)
    assert len(a.amplitudes) == 100
    assert a.amplitudes[0] == 12.0 + 60 + 50


def test_time_axis_falls_back_to_sample_rate():
    hdr = AScanHeader(sample_rate_hz=25e6, gate_start_ns=1000, gate_width_ns=0)
    a = AScanData(0, 0, [0.0] * 100, hdr)
    t = a.time_axis_ns
    assert t[1] - t[0] == pytest.approx(40.0)     # 1 / 25 MHz
    assert a.calc_thickness_mm(t[20], t[60]) == pytest.approx(40 * 40 * 5832 / 2e6)


def test_time_axis_uses_gate_width(tmp_path):
    idx = index_ascan_file(str(_write_ascan(tmp_path / "a.txt")))
    a = get_ascan_for_cell(idx, "0", "0")
    t = a.time_axis_ns
    assert t[-1] - t[0] == pytest.approx(3960)


def test_nearest_position_snaps_and_falls_back(tmp_path):
    idx = index_ascan_file(str(_write_ascan(tmp_path / "a.txt")))
    assert find_nearest_position(idx, 7.1, -4.0) == (6.0, -6.0)
    del idx.positions[(6.0, -6.0)]
    idx._xs = idx._ys = None
    assert find_nearest_position(idx, 7.1, -4.0) in {(6.0, 0.0), (12.0, -6.0), (0.0, -6.0)}


def test_get_index_is_cached_until_file_changes(tmp_path):
    f = _write_ascan(tmp_path / "a.txt")
    first = get_index(str(f))
    assert get_index(str(f)) is first
    _write_ascan(f, xs=(0.0, 6.0))
    import os
    os.utime(f, (os.path.getatime(f), os.path.getmtime(f) + 5))
    second = get_index(str(f))
    assert second is not first and second.count == 6
