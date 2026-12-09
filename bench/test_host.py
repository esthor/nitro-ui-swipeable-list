"""Tests for host.py's readings. Run with `python3 -m unittest discover -s bench`."""

from __future__ import annotations

import unittest

import host

# A Mac with a load average over 150 while its cores were 40% idle.
IOSTAT = """\
      cpu    load average
 us sy id   1m   5m   15m
 21  9 70  153.08 175.25 191.69
 38 22 40  153.08 175.25 191.69
"""

THERM_NORMAL = """\
Note: No thermal warning level has been recorded
Note: No performance warning level has been recorded
Note: No CPU power status has been recorded
"""


class CpuBusy(unittest.TestCase):
    def test_skips_the_average_since_boot(self) -> None:
        self.assertAlmostEqual(host.cpu_busy(IOSTAT), 0.60)

    def test_averages_later_lines(self) -> None:
        text = IOSTAT + " 10 10 80  150.00 170.00 190.00\n"
        self.assertAlmostEqual(host.cpu_busy(text), 0.40)

    def test_needs_a_line_after_the_average_since_boot(self) -> None:
        self.assertIsNone(host.cpu_busy("".join(IOSTAT.splitlines(keepends=True)[:3])))
        self.assertIsNone(host.cpu_busy(None))
        self.assertIsNone(host.cpu_busy("iostat: not permitted\n"))

    def test_ignores_headers(self) -> None:
        self.assertIsNone(host.iostat_idle(" us sy id   1m   5m   15m"))
        self.assertIsNone(host.iostat_idle("      cpu    load average"))
        self.assertEqual(host.iostat_idle(" 63 37  0  153.08 175.25 191.69"), 0)


class ThermalWarning(unittest.TestCase):
    # pmset prints a recorded level after the date, as `<Kind> Warning Level = <n>`.
    WARM = "2026-12-05 03:40:12 -0800 Thermal Warning Level = 2\n"

    def test_nothing_recorded_is_normal(self) -> None:
        self.assertIs(host.thermal_warning(THERM_NORMAL), False)

    def test_a_recorded_level_over_zero_warns(self) -> None:
        text = THERM_NORMAL.replace("Note: No thermal warning level has been recorded\n", self.WARM)
        self.assertIs(host.thermal_warning(text), True)

    def test_a_recorded_normal_level_is_normal(self) -> None:
        text = THERM_NORMAL.replace(
            "Note: No performance warning level has been recorded\n",
            "2026-12-05 03:40:12 -0800 Performance Warning Level = 0\n",
        )
        self.assertIs(host.thermal_warning(text), False)

    def test_a_read_error_is_unknown(self) -> None:
        # pmset prints getter errors to stdout and still exits 0; the 0 in the code isn't a level.
        text = THERM_NORMAL.replace(
            "Note: No thermal warning level has been recorded\n",
            "Error:Failed to get thermal warning level with error code 0xe00002bc\n",
        )
        self.assertIsNone(host.thermal_warning(text))
        text = THERM_NORMAL.replace(
            "Note: No CPU power status has been recorded\n", "Error: No CPU power status with error code 0xe00002bc\n"
        )
        self.assertIsNone(host.thermal_warning(text))

    def test_unrecognized_output_is_unknown(self) -> None:
        self.assertIsNone(host.thermal_warning(""))
        self.assertIsNone(host.thermal_warning("Thermal warning level: serious\n"))
        self.assertIsNone(host.thermal_warning("Note: No thermal warning level has been recorded\n"))

    def test_a_warning_holds_even_beside_an_unknown(self) -> None:
        self.assertIs(host.thermal_warning(self.WARM), True)

    def test_a_cpu_speed_limit_warns(self) -> None:
        self.assertIs(host.thermal_warning(" CPU_Speed_Limit = 80\n" + THERM_NORMAL), True)
        self.assertIs(host.thermal_warning(" CPU_Speed_Limit = 100\n" + THERM_NORMAL), False)

    def test_no_output_is_unknown(self) -> None:
        self.assertIsNone(host.thermal_warning(None))


class Deadline(unittest.TestCase):
    def test_a_probe_with_no_time_left_isnt_started(self) -> None:
        self.assertIsNone(host.timeout_until(0.0, 10))
        self.assertIsNone(host.probe(("/usr/bin/true",), 0.0, 10))

    def test_a_probe_runs_no_longer_than_the_time_left(self) -> None:
        left = host.timeout_until(host.time.monotonic() + 3, 10)
        assert left is not None
        self.assertLessEqual(left, 3)
        self.assertEqual(host.timeout_until(None, 10), 10)


class Holds(unittest.TestCase):
    def test_a_quiet_host_is_ready(self) -> None:
        self.assertEqual(host.holds(host.State(0.3, 1, False), 0.5), [])

    def test_the_limit_itself_is_ready(self) -> None:
        self.assertEqual(host.holds(host.State(0.5, 1, False), 0.5), [])

    def test_busy_cores_hold(self) -> None:
        self.assertEqual(host.holds(host.State(0.62, 1, False), 0.5), ["the cores were 62% busy, over the limit of 50%"])

    def test_memory_pressure_and_heat_hold(self) -> None:
        self.assertEqual(
            host.holds(host.State(0.1, 2, True), 0.5),
            ["memory pressure was above normal (level 2)", "a thermal or performance warning was recorded"],
        )

    def test_a_failed_reading_holds(self) -> None:
        self.assertEqual(len(host.holds(host.State(None, None, None), 0.5)), 3)

    def test_memory_pressure_reads_a_level(self) -> None:
        self.assertEqual(host.memory_pressure("1\n"), 1)
        self.assertIsNone(host.memory_pressure(None))
        self.assertIsNone(host.memory_pressure("sysctl: unknown oid\n"))


if __name__ == "__main__":
    unittest.main()
