"""Tests for run.py's host gate. Run with `python3 -m unittest discover -s bench`."""

from __future__ import annotations

import unittest
from unittest import mock

import host
import run

QUIET = host.State(0.2, 1, False)
BUSY = host.State(0.9, 1, False)


class Clock:
    """A monotonic clock that moves when the gate sleeps or reads the host, and by `tick` each time it's read."""

    def __init__(self, tick: float = 0.0) -> None:
        self.now = 1000.0
        self.tick = tick
        self.deadlines: list[float | None] = []

    def monotonic(self) -> float:
        now = self.now
        self.now += self.tick
        return now

    def sleep(self, seconds: float) -> None:
        assert seconds >= 0
        self.now += seconds

    def reader(self, *states: host.State):
        queue = list(states)

        def read(deadline: float | None = None) -> host.State:
            self.deadlines.append(deadline)
            self.now += host.WINDOW_SECONDS
            return queue.pop(0) if len(queue) > 1 else queue[0]

        return read


class WaitForHost(unittest.TestCase):
    def wait(self, clock: Clock, read, patience: float) -> host.State | None:
        with (
            mock.patch.object(run.time, "monotonic", clock.monotonic),
            mock.patch.object(run.time, "sleep", clock.sleep),
            mock.patch.object(run.host, "read", read),
            mock.patch("builtins.print"),
        ):
            return run.wait_for_host(0.5, patience, "in a test")

    def test_without_a_limit_it_reads_nothing(self) -> None:
        self.assertIsNone(run.wait_for_host(None, 900, "in a test"))

    def test_a_quiet_host_is_admitted_with_its_reading(self) -> None:
        clock = Clock()
        self.assertEqual(self.wait(clock, clock.reader(QUIET), 900), QUIET)
        self.assertEqual(clock.deadlines, [1900.0])

    def test_it_waits_for_the_cores_to_settle(self) -> None:
        clock = Clock()
        self.assertEqual(self.wait(clock, clock.reader(BUSY, BUSY, QUIET), 900), QUIET)
        self.assertEqual(len(clock.deadlines), 3)

    def test_a_busy_host_stops_it_within_the_patience(self) -> None:
        clock = Clock()
        with self.assertRaises(run.Halt) as stopped:
            self.wait(clock, clock.reader(BUSY), 100)
        self.assertLessEqual(clock.now, 1100.0)
        self.assertIn("the cores were 90% busy, over the limit of 50%", str(stopped.exception))
        # Every reading had the same deadline, and one last reading was taken near it.
        self.assertEqual(set(clock.deadlines), {1100.0})
        self.assertGreaterEqual(clock.now, 1100.0 - host.READING_SECONDS)

    def test_the_shortest_patience_takes_a_reading_though_time_passes(self) -> None:
        # Every clock read is a millisecond later, so less than a reading's time is left by the first one.
        clock = Clock(tick=0.001)
        self.assertEqual(self.wait(clock, clock.reader(QUIET), host.READING_SECONDS), QUIET)
        self.assertEqual(clock.deadlines, [1000.0 + host.READING_SECONDS])

    def test_the_shortest_patience_stops_after_one_busy_reading(self) -> None:
        clock = Clock(tick=0.001)
        with self.assertRaises(run.Halt) as stopped:
            self.wait(clock, clock.reader(BUSY), host.READING_SECONDS)
        self.assertEqual(len(clock.deadlines), 1)
        self.assertLessEqual(clock.now, 1000.0 + host.READING_SECONDS)
        self.assertIn("the cores were 90% busy", str(stopped.exception))

    def test_the_option_refuses_a_patience_shorter_than_a_reading_or_endless(self) -> None:
        self.assertEqual(run.patience("1800"), 1800.0)
        self.assertEqual(run.patience(str(host.READING_SECONDS)), float(host.READING_SECONDS))
        for text in (str(host.READING_SECONDS - 1), "nan", "inf", "-inf"):
            with self.subTest(text=text), self.assertRaises(run.argparse.ArgumentTypeError):
                run.patience(text)


if __name__ == "__main__":
    unittest.main()
