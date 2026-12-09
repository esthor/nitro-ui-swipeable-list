"""Tests for how analyze.py orders a recording's frames. Run with `python3 -m unittest discover -s bench`."""

from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest import mock

import analyze

TICK = Fraction(1, 600)
REFRESH = 1 / 60


def frames(*ticks: int, mafd: float = 1.0) -> list[tuple[Fraction, float]]:
    return [(tick * TICK, mafd) for tick in ticks]


class InOrder(unittest.TestCase):
    def test_times_in_order_are_all_kept(self) -> None:
        self.assertEqual(analyze.in_order([1, 2, 3]), [0, 1, 2])

    def test_a_time_earlier_than_any_before_it_is_dropped(self) -> None:
        # The order a recording's last packets came in, then the flushed frame at its decode time.
        times = [25366, 25364, 25362, 25365, 25403, 25373, 25367, 25392, 20203]
        self.assertEqual([times[i] for i in analyze.in_order(times)], [25366, 25403])

    def test_a_repeated_time_is_dropped(self) -> None:
        self.assertEqual(analyze.in_order([1, 2, 2, 3]), [0, 1, 3])

    def test_nothing_is_kept_from_nothing(self) -> None:
        self.assertEqual(analyze.in_order([]), [])


class AnalyzeRun(unittest.TestCase):
    """A swipe window from 1 s to 2 s of the recording, whose last frame comes back inside it."""

    def run_with(self, changes: list[tuple[Fraction, float]]) -> dict[str, object]:
        origin = 1000.0
        record = {
            "app": "original", "scenario": "swipe", "run": 1, "driver_status": 0,
            "recording_started_at": origin, "launched_at": origin + 0.1, "driver_started_at": origin + 0.5,
            "marks": {"swipe-start": origin + 1, "swipe-end": origin + 2},
            "load_average": {"before": [1.0, 1.0, 1.0]},
        }
        samples = [{"t": origin + t / 10, "cpu": t / 100, "footprint": 2**20} for t in range(0, 31)]
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "run.json").write_text(json.dumps(record))
            Path(folder, "samples.json").write_text(json.dumps(samples))
            with mock.patch.object(analyze, "frame_changes", return_value=changes), mock.patch.object(
                analyze, "launch_time", return_value=None
            ):
                return analyze.analyze_run(Path(folder), REFRESH)

    def test_a_frame_flushed_at_an_earlier_time_is_dropped(self) -> None:
        # Frames every 10 ticks (1/60 s) through the window, two after it, then one flushed at 1.5 s.
        ticks = list(range(600, 1201, 10)) + [1250, 1260, 900]
        result = self.run_with(frames(*ticks))
        gaps = [gap for _, gap in result["_timeline"]["gaps"]]  # type: ignore[index]
        self.assertEqual(result["frames_out_of_order"], 1)
        self.assertEqual(result["frames"], 60)
        self.assertTrue(all(gap > 0 for gap in gaps))
        self.assertEqual(result["hitches"], 0)
        self.assertAlmostEqual(result["motion_fps"], 60)  # type: ignore[arg-type]

    def test_frames_dropped_outside_the_window_arent_counted(self) -> None:
        ticks = list(range(600, 1201, 10)) + [1250, 1240]
        result = self.run_with(frames(*ticks))
        self.assertEqual(result["frames_out_of_order"], 0)
        self.assertEqual(result["frames"], 60)

    def test_a_frame_out_of_order_inside_the_window_leaves_a_longer_gap(self) -> None:
        # 960 comes after 970 and is dropped, so 950 to 970 is one gap of two refresh intervals.
        ticks = [t for t in range(600, 1201, 10) if t != 960]
        ticks.insert(ticks.index(970) + 1, 960)
        result = self.run_with(frames(*ticks))
        self.assertEqual(result["frames_out_of_order"], 1)
        self.assertEqual(result["frames"], 59)
        self.assertEqual(result["hitches"], 1)


class Thumbnails(unittest.TestCase):
    def test_a_thumbnail_out_of_time_order_is_dropped_with_its_time(self) -> None:
        width, height = analyze.THUMB_WIDTH, 2
        raw = b"".join(bytes([value]) * width * height for value in (10, 20, 30, 40))
        outputs = iter(
            [
                subprocess.CompletedProcess([], 0, stdout="0.0\n0.2\n0.1\n0.3\n"),
                subprocess.CompletedProcess([], 0, stdout=f"{width},{height}\n"),
                subprocess.CompletedProcess([], 0, stdout=raw),
            ]
        )
        with mock.patch.object(analyze.subprocess, "run", side_effect=lambda *a, **k: next(outputs)):
            times, thumbs, size = analyze.thumbnails(Path("screen.mp4"), 1.0)
        self.assertEqual(times, [0.0, 0.2, 0.3])
        self.assertEqual([thumb[0] for thumb in thumbs], [10, 20, 40])
        self.assertEqual(size, width * height)


if __name__ == "__main__":
    unittest.main()
