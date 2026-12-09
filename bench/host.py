"""Whether the Mac running the benchmark is quiet enough to measure on.

The gate reads how busy the cores are, not the load average. On macOS the load average counts
runnable threads, which a simulator's boot, a browser's renderers or Spotlight lift into the
hundreds while half the cores sit idle, so a load limit can hold a quiet Mac indefinitely.
Memory pressure and thermal or performance warnings hold too, since either slows every process.
"""

from __future__ import annotations

import dataclasses
import re
import subprocess
import time

# iostat measures the cores over this window. Its first line is the average since boot.
WINDOW_SECONDS = 5
# The time a reading may need: the window, and the start-up of its three probes.
READING_SECONDS = WINDOW_SECONDS + 5


@dataclasses.dataclass(frozen=True)
class State:
    # The share of all cores busy over the window, from 0 to 1.
    cpu_busy: float | None
    # kern.memorystatus_vm_pressure_level: 1 is normal, 2 a warning and 4 critical.
    memory_pressure: int | None
    thermal_warning: bool | None


def output(*command: str, timeout: float) -> str | None:
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def iostat_idle(line: str) -> int | None:
    """The idle percentage on a data line of `iostat -n 0 -C` (`us sy id 1m 5m 15m`), or None for other lines."""
    columns = line.split()
    if len(columns) != 6 or not columns[2].isdigit():
        return None
    return min(int(columns[2]), 100)


def cpu_busy(text: str | None) -> float | None:
    """The share of the cores busy over the window, from `iostat -n 0 -C -w <seconds> -c <count>`.

    The first data line, the average since boot, is skipped, and the rest are averaged.
    """
    idles = [idle for line in (text or "").splitlines() if (idle := iostat_idle(line)) is not None][1:]
    if not idles:
        return None
    return (100 - sum(idles) / len(idles)) / 100


def memory_pressure(text: str | None) -> int | None:
    value = (text or "").strip()
    return int(value) if value.isdigit() else None


def thermal_warning(text: str | None) -> bool | None:
    """Whether `pmset -g therm` reports a thermal or performance warning or a CPU speed limit, or None if it can't tell.

    For each kind, pmset prints a note that no level has been recorded, the recorded level as
    `<Kind> Warning Level = <n>`, where 0 is normal, or an error line, and it exits 0 either
    way. An error, or output that has neither the note nor a level, reads as unknown, so it
    holds. A CPU speed limit under 100 means the CPU is throttled.
    """
    if text is None or re.search(r"^\s*Error", text, re.MULTILINE):
        return None
    limit = re.search(r"^\s*CPU_Speed_Limit\s*=\s*(\d+)\s*$", text, re.MULTILINE)
    warned = bool(limit and int(limit.group(1)) < 100)
    unknown = False
    for kind in ("thermal", "performance"):
        if re.search(rf"^Note: No {kind} warning level has been recorded\s*$", text, re.IGNORECASE | re.MULTILINE):
            continue
        level = re.search(rf"\b{kind} Warning Level = (-?\d+)\s*$", text, re.IGNORECASE | re.MULTILINE)
        if level is None:
            unknown = True
        elif int(level.group(1)) != 0:
            warned = True
    if warned:
        return True
    return None if unknown else False


def timeout_until(deadline: float | None, longest: float) -> float | None:
    """How long a probe may run: `longest`, cut to the time left before the deadline, or None if none is left."""
    if deadline is None:
        return longest
    left = deadline - time.monotonic()
    return min(longest, left) if left > 0 else None


def probe(command: tuple[str, ...], deadline: float | None, longest: float) -> str | None:
    timeout = timeout_until(deadline, longest)
    return output(*command, timeout=timeout) if timeout is not None else None


def read(deadline: float | None = None) -> State:
    """Samples the cores over the window, and reads memory pressure and thermal state.

    Every probe ends by the deadline, a `time.monotonic()` value: one with no time left isn't
    started, and its reading is unknown.
    """
    iostat = ("/usr/sbin/iostat", "-n", "0", "-C", "-w", str(WINDOW_SECONDS), "-c", "2")
    pressure = ("/usr/sbin/sysctl", "-n", "kern.memorystatus_vm_pressure_level")
    return State(
        cpu_busy=cpu_busy(probe(iostat, deadline, WINDOW_SECONDS + 30)),
        memory_pressure=memory_pressure(probe(pressure, deadline, 10)),
        thermal_warning=thermal_warning(probe(("/usr/bin/pmset", "-g", "therm"), deadline, 10)),
    )


def holds(state: State, max_busy: float) -> list[str]:
    """What keeps the host from being measured on, or nothing when it's ready. A reading that fails holds too."""
    reasons = []
    if state.cpu_busy is None:
        reasons.append("iostat gave no CPU sample")
    elif state.cpu_busy > max_busy:
        reasons.append(f"the cores were {state.cpu_busy:.0%} busy, over the limit of {max_busy:.0%}")
    if state.memory_pressure is None:
        reasons.append("the memory pressure level couldn't be read")
    elif state.memory_pressure > 1:
        reasons.append(f"memory pressure was above normal (level {state.memory_pressure})")
    if state.thermal_warning is None:
        reasons.append("the thermal state couldn't be read")
    elif state.thermal_warning:
        reasons.append("a thermal or performance warning was recorded")
    return reasons
