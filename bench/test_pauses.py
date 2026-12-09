"""Tests for pauses.py's cutoff and drag split. Run with `python3 -m unittest discover -s bench`."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pauses

REFRESH = 1 / 60


def steady(start: float, count: int, gap: float = REFRESH) -> list[tuple[float, float]]:
    """`count` frames `gap` apart, the first one ending at `start` + `gap`."""
    return [(start + gap * (i + 1), gap) for i in range(count)]


class SetAside(unittest.TestCase):
    def test_gaps_over_the_cutoff_are_set_aside_and_counted(self) -> None:
        gaps = [REFRESH] * 58 + [0.1, 0.24]
        result = pauses.set_aside(gaps, 0.2, REFRESH)
        self.assertEqual(result["set_aside"], 1)
        self.assertEqual(result["hitches"], 1)
        self.assertAlmostEqual(result["frame_ms_max"], 100)
        self.assertEqual(result, {**pauses.measures(gaps[:59], REFRESH), "set_aside": 1})

    def test_a_gap_at_the_cutoff_is_kept(self) -> None:
        self.assertEqual(pauses.set_aside([REFRESH, 0.2], 0.2, REFRESH)["set_aside"], 0)

    def test_nothing_left_stops(self) -> None:
        with self.assertRaises(SystemExit):
            pauses.set_aside([0.24], 0.2, REFRESH)

    def test_the_measures_follow_the_analyzer(self) -> None:
        # Two frames of two refresh intervals each lose one interval to hitches.
        result = pauses.measures([REFRESH] * 8 + [2 * REFRESH] * 2, REFRESH)
        self.assertEqual(result["hitches"], 2)
        self.assertAlmostEqual(result["motion_fps"], 10 / (12 * REFRESH))
        self.assertAlmostEqual(result["hitch_ms_per_s"], 1000 * 2 * REFRESH / (12 * REFRESH))


class Drags(unittest.TestCase):
    def test_a_stretch_longer_than_the_rest_starts_a_drag(self) -> None:
        first = steady(1.0, 10)
        second = steady(first[-1][0] + 0.9, 10)
        self.assertEqual(pauses.drags(first + second), [[REFRESH] * 10, [REFRESH] * 10])

    def test_a_shorter_stop_stays_in_its_drag(self) -> None:
        # A 0.3 s stop is a gap the analyzer left out, so the next frame's gap starts 0.3 s on.
        first = steady(1.0, 10)
        rest = steady(first[-1][0] + 0.3, 10)
        self.assertEqual(pauses.drags(first + rest), [[REFRESH] * 20])

    def test_nothing_splits_into_nothing(self) -> None:
        self.assertEqual(pauses.drags([]), [])


class ByRow(unittest.TestCase):
    def run_of(self, drag_count: int) -> list[tuple[float, float]]:
        gaps: list[tuple[float, float]] = []
        start = 1.0
        for drag in range(drag_count):
            frames = steady(start, 5, REFRESH * (drag + 1))
            gaps += frames
            start = frames[-1][0] + 1.1
        return gaps

    def test_each_row_has_its_two_drags_in_order(self) -> None:
        rows = pauses.by_row(self.run_of(4))
        self.assertEqual(rows, [[REFRESH] * 5 + [2 * REFRESH] * 5, [3 * REFRESH] * 5 + [4 * REFRESH] * 5])

    def test_drags_that_dont_pair_up_are_refused(self) -> None:
        with self.assertRaises(ValueError):
            pauses.by_row(self.run_of(3))
        with self.assertRaises(ValueError):
            pauses.by_row([])


class Command(unittest.TestCase):
    """The command reads summary.json for which run is which, and each run's timeline."""

    def results(self, folder: Path, runs: list[dict[str, object]], gaps: dict[str, list[tuple[float, float]]]) -> None:
        Path(folder, "summary.json").write_text(json.dumps({"runs": runs}))
        for name, run_gaps in gaps.items():
            Path(folder, name).mkdir()
            Path(folder, name, "timeline.json").write_text(json.dumps({"refresh_ms": 1000 * REFRESH, "gaps": run_gaps}))

    def run_command(self, *args: str) -> str:
        output = io.StringIO()
        with mock.patch.object(sys, "argv", ["pauses.py", *args]), contextlib.redirect_stdout(output):
            pauses.main()
        return output.getvalue()

    def run_entry(self, folder: str, app: str, scenario: str = "scroll", **extra: object) -> dict[str, object]:
        return {"folder": folder, "app": app, "scenario": scenario, "driver_status": 0, **extra}

    def test_aside_counts_only_measured_runs_of_the_scenario(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            runs = [
                self.run_entry("00-scroll-original", "original"),
                self.run_entry("00-scroll-port", "port"),
                self.run_entry("01-scroll-port", "port", driver_status=1),
                self.run_entry("02-scroll-port", "port", error="no marks"),
                self.run_entry("00-swipe-port", "port", scenario="swipe"),
            ]
            pause = [(10.0, 0.24)]
            self.results(Path(folder), runs, {"00-scroll-original": steady(1.0, 60) + pause, "00-scroll-port": steady(1.0, 60)})
            output = self.run_command("aside", folder, "scroll", "--over", "0.2")
        self.assertIn("(original: 1 runs, port: 1 runs)", output)
        self.assertIn("| gaps set aside | 1 (1–1) | 0 (0–0) |", output)
        self.assertIn("| frames per second in motion | 60.0 (60.0–60.0) | 60.0 (60.0–60.0) |", output)

    def test_aside_refuses_a_cutoff_past_the_analyzers(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.results(Path(folder), [self.run_entry("00-scroll-port", "port")], {"00-scroll-port": steady(1.0, 5)})
            with self.assertRaises(SystemExit):
                self.run_command("aside", folder, "scroll", "--over", "0.3")

    def test_rows_reports_each_dragged_row(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            gaps = ByRow().run_of(4)
            self.results(Path(folder), [self.run_entry("00-drag-port", "port", scenario="drag")], {"00-drag-port": gaps})
            output = self.run_command("rows", folder)
        self.assertIn("## drag, the first row dragged (port: 1 runs)", output)
        self.assertIn("## drag, the second row dragged (port: 1 runs)", output)
        self.assertIn("| hitches | 5 (5–5) |", output)

    def test_a_run_that_doesnt_split_into_rows_is_named(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            gaps = ByRow().run_of(3)
            self.results(Path(folder), [self.run_entry("00-drag-port", "port", scenario="drag")], {"00-drag-port": gaps})
            with self.assertRaises(SystemExit) as stop:
                self.run_command("rows", folder)
        self.assertIn("00-drag-port splits into 3 drags", str(stop.exception))

    def test_a_missing_timeline_or_a_gap_under_zero_stops(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.results(Path(folder), [self.run_entry("00-scroll-port", "port")], {})
            with self.assertRaises(SystemExit):
                self.run_command("aside", folder, "scroll")
        with tempfile.TemporaryDirectory() as folder:
            self.results(Path(folder), [self.run_entry("00-scroll-port", "port")], {"00-scroll-port": [(1.0, REFRESH), (0.9, -0.1)]})
            with self.assertRaises(SystemExit):
                self.run_command("aside", folder, "scroll")


if __name__ == "__main__":
    unittest.main()
