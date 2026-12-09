"""Turns the run folders that `run.py` writes into numbers, per app and scenario.

Frame times come from the screen recording. The simulator's recorder writes a frame
when the screen changes, so during motion the gap between changed frames is the time the
app took to put up its next frame; a gap longer than one and a half refresh intervals is
a hitch. Gaps over `IDLE_GAP` are treated as the screen resting between gestures. Each gap
is the exact difference of two frames' integer timestamps in the stream's time base, so a
gap that falls on a threshold isn't pushed across it by rounding.

The recorder can write frames out of time order, mostly as it stops: a frame's time can be
earlier than the one before it, and ffmpeg can give the last frame it flushes the stream's
decode time instead, seconds earlier still. A frame whose time isn't later than every frame
before it is dropped, so no gap is negative and no frame lands back inside a scenario's
window. Each run records how many frames inside its window were dropped, and the analyzer
names those runs.

The refresh interval is the display's: the rate the simulator's device type declares for
its screen, which `run.py` records in `device.json`, or `--refresh-hz` when given. It isn't
inferred from the recordings, since an app that misses every other refresh would look like
a slower display. Without either, the analyzer stops. If the median gap is more than a tenth
shorter than the interval, the display is faster than that, and the analyzer stops and asks
for the real rate.

Launch time is read from the same recording: from the first frame that differs from the
home screen to the first frame that matches the settled first screen and stays matching.

CPU and memory come from the host-side samples of the app's process. CPU is reported as
a percentage of one core over the scenario's window, for the app and for the simulator's
render server, which composites the app's layers (shadows included) outside the app's
process, and for both together.

Writes `summary.json` and, per run, `timeline.json` (frame gaps and usage over time, for
the overlays), and prints a table of medians with their ranges.
"""

from __future__ import annotations

import argparse
import fractions
import json
import os
import plistlib
import re
import statistics
import subprocess
from collections.abc import Sequence
from pathlib import Path

IDLE_GAP = 0.25
CHANGED_MAFD = 0.02
MATCH_MAFD = 1.0
THUMB_WIDTH = 96
# The median frame gap, in refresh intervals, below which the given refresh rate is taken to
# be slower than the display's.
FAST_MEDIAN_GAP = 0.9
FRAME = re.compile(r"frame:\s*\d+\s+pts:\s*(-?\d+)\s+pts_time:\s*(\S+)")
MAFD = re.compile(r"lavfi\.scd\.mafd=(\S+)")


def time_base(video: Path) -> fractions.Fraction:
    """The video stream's time base: the length of one timestamp tick, in seconds."""
    text = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=time_base", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()
    return fractions.Fraction(text)


def rounding(printed: str) -> fractions.Fraction:
    """The most a number printed as `printed` can be off by, exactly: half a unit in its last digit."""
    mantissa, _, exponent = printed.lower().partition("e")
    decimals = len(mantissa.partition(".")[2])
    return fractions.Fraction(1, 2) * fractions.Fraction(10) ** (int(exponent or 0) - decimals)


def frame_changes(video: Path) -> list[tuple[fractions.Fraction, float]]:
    """Each frame's exact time and its mean absolute difference from the frame before.

    Times are the frames' integer timestamps times the stream's time base. ffmpeg prints
    each frame's time rounded beside its timestamp, to six significant digits in some
    versions and six decimal places in others; any frame whose two disagree by more than
    the printed digits allow stops the analysis, as the timestamps would then be in another
    base.
    """
    tick = time_base(video)
    output = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-fps_mode", "passthrough",
            "-vf", "scdet=threshold=100,metadata=print:file=-", "-f", "null", "-",
        ],
        capture_output=True, text=True, check=True,
    ).stdout
    frames: list[tuple[fractions.Fraction, float]] = []
    time: fractions.Fraction | None = None
    for line in output.splitlines():
        if match := FRAME.match(line):
            time = int(match.group(1)) * tick
            if abs(time - fractions.Fraction(match.group(2))) > rounding(match.group(2)):
                raise SystemExit(
                    f"{video}: a frame's timestamp {match.group(1)} in the time base {tick} doesn't match its "
                    f"printed time {match.group(2)} s."
                )
        elif (match := MAFD.match(line)) and time is not None:
            frames.append((time, float(match.group(1))))
            time = None
    return frames


def in_order(times: Sequence[float | fractions.Fraction]) -> list[int]:
    """The indices of the times later than every time before them, in order."""
    kept: list[int] = []
    for i, time in enumerate(times):
        if not kept or time > times[kept[-1]]:
            kept.append(i)
    return kept


def thumbnails(video: Path, until: float) -> tuple[list[float], list[bytes], int]:
    """Small grey frames from the start of the recording up to `until` seconds, with their times, in time order."""
    times = [
        float(t)
        for t in subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v", "-read_intervals", f"%{until:.3f}",
                "-show_entries", "frame=best_effort_timestamp_time", "-of", "default=noprint_wrappers=1:nokey=1", str(video),
            ],
            capture_output=True, text=True, check=True,
        ).stdout.split()
        if t.strip()
    ]
    width = THUMB_WIDTH
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=True,
    ).stdout.strip().split(",")
    height = round(int(probe[1]) * width / int(probe[0]) / 2) * 2
    raw = subprocess.run(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(video), "-t", f"{until:.3f}", "-fps_mode", "passthrough",
            "-vf", f"scale={width}:{height}:flags=area,format=gray", "-f", "rawvideo", "-",
        ],
        capture_output=True, check=True,
    ).stdout
    size = width * height
    frames = [raw[i : i + size] for i in range(0, len(raw) - size + 1, size)]
    count = min(len(times), len(frames))
    kept = in_order(times[:count])
    return [times[i] for i in kept], [frames[i] for i in kept], size


def difference(a: bytes, b: bytes) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def launch_time(video: Path, launch_at: float, settled_at: float) -> dict[str, float] | None:
    """Seconds from the launch's first frame to the settled first screen, from the recording."""
    times, frames, _ = thumbnails(video, settled_at)
    if len(frames) < 3:
        return None
    before = [i for i, t in enumerate(times) if t < launch_at - 0.3]
    home = frames[before[-1]] if before else frames[0]
    reference = frames[-1]
    start = next(
        (i for i, t in enumerate(times) if t >= launch_at - 0.3 and difference(frames[i], home) > MATCH_MAFD), None
    )
    if start is None:
        return None
    settled = None
    for i in range(len(frames) - 1, start - 1, -1):
        if difference(frames[i], reference) >= MATCH_MAFD:
            break
        settled = i
    if settled is None:
        return None
    return {"launch_started": times[start], "content_settled": times[settled], "seconds": times[settled] - times[start]}


def motion_gaps(frames: list[tuple[fractions.Fraction, float]], start: float, end: float) -> list[tuple[float, float]]:
    """(time, gap) for each changed frame inside a window that follows another changed frame.

    Gaps are subtracted exactly, then given in seconds as floats.
    """
    changed = [t for t, mafd in frames if start <= t <= end and mafd > CHANGED_MAFD]
    gaps = []
    for previous, current in zip(changed, changed[1:]):
        gap = float(current - previous)
        if gap <= IDLE_GAP:
            gaps.append((float(current), gap))
    return gaps


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return float("nan")
    position = (len(ordered) - 1) * fraction
    low = int(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def at(samples: list[dict[str, float]], when: float, key: str) -> float | None:
    """A sampled value at a host time, interpolated between the samples either side."""
    before = [s for s in samples if s["t"] <= when]
    after = [s for s in samples if s["t"] >= when]
    if not before or not after:
        return None
    a, b = before[-1], after[0]
    if b["t"] == a["t"]:
        return a[key]
    return a[key] + (b[key] - a[key]) * (when - a["t"]) / (b["t"] - a["t"])


def analyze_run(folder: Path, refresh: float) -> dict[str, object]:
    record = json.loads((folder / "run.json").read_text())
    samples = json.loads((folder / "samples.json").read_text())
    video = folder / "screen.mp4"
    origin = record["recording_started_at"]
    scenario = record["scenario"]
    marks = record["marks"]
    start = marks.get(f"{scenario}-start")
    end = marks.get(f"{scenario}-end")
    result: dict[str, object] = {
        "folder": folder.name, "app": record["app"], "scenario": scenario, "run": record["run"],
        "driver_status": record["driver_status"], "load_average": record["load_average"]["before"][0],
        # The share of the host's cores busy just before the run, recorded when run.py gated on it.
        "cpu_busy": (record.get("host") or {}).get("cpu_busy"),
    }

    changes = frame_changes(video)
    kept = set(in_order([time for time, _ in changes]))
    frames = [change for i, change in enumerate(changes) if i in kept]
    dropped = [time for i, (time, _) in enumerate(changes) if i not in kept]
    launch = launch_time(video, record["launched_at"] - origin, record["driver_started_at"] - origin)
    result["launch_seconds"] = launch["seconds"] if launch else None
    # rusage counts from the process's start, so CPU time at the driver's start is the launch's cost.
    result["launch_cpu_seconds"] = at(samples, record["driver_started_at"], "cpu")
    settled_footprint = at(samples, record["driver_started_at"], "footprint")
    result["launch_footprint_mb"] = settled_footprint / 2**20 if settled_footprint is not None else None

    if start is None or end is None:
        result["error"] = "The driver didn't mark the scenario's start and end."
        return result

    window = [s for s in samples if start <= s["t"] <= end]
    cpu_start, cpu_end = at(samples, start, "cpu"), at(samples, end, "cpu")
    if cpu_start is not None and cpu_end is not None:
        result["cpu_percent"] = 100 * (cpu_end - cpu_start) / (end - start)
    # Older runs have no render-server samples, and a sample has none once it has exited.
    rendered = [s for s in samples if s.get("render_cpu") is not None]
    render_start, render_end = at(rendered, start, "render_cpu"), at(rendered, end, "render_cpu")
    if render_start is not None and render_end is not None:
        result["render_cpu_percent"] = 100 * (render_end - render_start) / (end - start)
        if "cpu_percent" in result:
            result["total_cpu_percent"] = result["cpu_percent"] + result["render_cpu_percent"]
    if window:
        result["footprint_mb_end"] = window[-1]["footprint"] / 2**20
        result["footprint_mb_max"] = max(s["footprint"] for s in window) / 2**20

    # Frames dropped for coming out of time order, counted when their times fall inside the window.
    result["frames_out_of_order"] = sum(1 for time in dropped if start - origin <= time <= end - origin)
    gaps = motion_gaps(frames, start - origin, end - origin)
    values = [gap for _, gap in gaps]
    result["frames"] = len(values)
    if values:
        result["frame_ms_p50"] = 1000 * percentile(values, 0.50)
        result["frame_ms_p95"] = 1000 * percentile(values, 0.95)
        result["frame_ms_p99"] = 1000 * percentile(values, 0.99)
        result["frame_ms_max"] = 1000 * max(values)
        result["motion_fps"] = len(values) / sum(values)
    hitches = [gap for gap in values if gap > 1.5 * refresh]
    motion = sum(values)
    result["hitches"] = len(hitches)
    result["hitch_ms_per_s"] = 1000 * sum(gap - refresh for gap in hitches) / motion if motion else None
    result["_gaps"] = values

    # Written by main once the refresh rate is checked against every run's gaps.
    result["_timeline"] = {
        "origin": origin,
        "refresh_ms": 1000 * refresh,
        "launch": launch,
        "window": [start - origin, end - origin],
        "gaps": gaps,
        "usage": [
            {
                "t": s["t"] - origin,
                "cpu": s["cpu"],
                "render_cpu": s.get("render_cpu"),
                "footprint_mb": s["footprint"] / 2**20,
            }
            for s in samples
        ],
    }
    return result


def check_refresh(results: list[dict[str, object]], refresh: float) -> None:
    """Stops when the median frame gap is more than a tenth shorter than the refresh interval.

    The recorder stamps each frame when it captures it, so single gaps scatter either side of
    the interval, a short one usually beside a long one, and more so on a busy host. A count
    of short gaps would grow with that scatter. The median stays on the interval, and falls
    below it only when the display refreshes faster. The tenth leaves room for a time base
    whose whole ticks put the median slightly short of the interval, so a display less than
    a tenth faster than the given rate isn't told apart from it.
    """
    gaps = [gap for result in results for gap in result.get("_gaps", [])]  # type: ignore[attr-defined]
    if not gaps:
        return
    median = statistics.median(gaps)
    if median < FAST_MEDIAN_GAP * refresh:
        raise SystemExit(
            f"The median of {len(gaps)} frame gaps is {1000 * median:.2f} ms, more than a tenth "
            f"shorter than the {1000 * refresh:.2f} ms interval, so the display refreshes faster than "
            f"{1 / refresh:g} Hz. Pass its rate with --refresh-hz."
        )


def bundle_sizes(apps: list[dict[str, str]]) -> dict[str, dict[str, float]]:
    sizes = {}
    for app in apps:
        root = Path(app["path"])
        total = javascript = 0
        for folder, _, files in os.walk(root):
            for name in files:
                size = os.lstat(os.path.join(folder, name)).st_size
                total += size
                if name.endswith((".jsbundle", ".hbc", ".bundle.js")):
                    javascript += size
        with open(root / "Info.plist", "rb") as info:
            executable = root / plistlib.load(info)["CFBundleExecutable"]
        sizes[app["name"]] = {
            "app_mb": total / 2**20,
            "executable_mb": executable.stat().st_size / 2**20,
            "javascript_mb": javascript / 2**20,
        }
    return sizes


METRICS = (
    ("launch_seconds", "launch to content (s)", 3),
    ("launch_cpu_seconds", "CPU to settle after launch (s)", 3),
    ("launch_footprint_mb", "memory after launch (MB)", 1),
    ("cpu_percent", "CPU during scenario (% of a core)", 1),
    ("render_cpu_percent", "render server CPU during scenario (% of a core)", 1),
    ("total_cpu_percent", "app and render server CPU (% of a core)", 1),
    ("footprint_mb_max", "peak memory in scenario (MB)", 1),
    ("motion_fps", "frames per second in motion", 1),
    ("frame_ms_p50", "frame time p50 (ms)", 2),
    ("frame_ms_p95", "frame time p95 (ms)", 2),
    ("frame_ms_p99", "frame time p99 (ms)", 2),
    ("frame_ms_max", "frame time max (ms)", 1),
    ("hitches", "hitches", 0),
    ("hitch_ms_per_s", "hitch time (ms per s)", 2),
)


def summarize(results: list[dict[str, object]]) -> dict[str, dict[str, dict[str, object]]]:
    groups: dict[tuple[str, str], list[dict[str, object]]] = {}
    for result in results:
        if "error" in result or result["driver_status"] != 0:
            continue
        groups.setdefault((str(result["scenario"]), str(result["app"])), []).append(result)
    summary: dict[str, dict[str, dict[str, object]]] = {}
    for (scenario, app), runs in sorted(groups.items()):
        entry: dict[str, object] = {"runs": len(runs)}
        for key, _, _ in METRICS:
            values = [float(r[key]) for r in runs if r.get(key) is not None]  # type: ignore[arg-type]
            if values:
                entry[key] = {"median": statistics.median(values), "min": min(values), "max": max(values)}
        summary.setdefault(scenario, {})[app] = entry
    return summary


def print_table(summary: dict[str, dict[str, dict[str, object]]]) -> None:
    for scenario, apps in summary.items():
        names = list(apps)
        counts = ", ".join(f"{name}: {apps[name]['runs']} runs" for name in names)
        print(f"\n## {scenario} ({counts})\n")
        print("| metric | " + " | ".join(names) + " |")
        print("| --- |" + " --- |" * len(names))
        for key, label, digits in METRICS:
            cells = []
            for name in names:
                value = apps[name].get(key)
                if isinstance(value, dict):
                    cells.append(f"{value['median']:.{digits}f} ({value['min']:.{digits}f}–{value['max']:.{digits}f})")
                else:
                    cells.append("–")
            if any(cell != "–" for cell in cells):
                print(f"| {label} | " + " | ".join(cells) + " |")


def refresh_rate(results: Path, given: float | None) -> float:
    """The display's refresh rate in hertz: the one given, else the one run.py recorded."""
    if given is not None:
        if given <= 0:
            raise SystemExit("--refresh-hz must be positive.")
        return given
    try:
        recorded = json.loads((results / "device.json").read_text()).get("refresh_hz")
    except FileNotFoundError:
        recorded = None
    if not recorded or recorded <= 0:
        raise SystemExit(f"{results} doesn't record the display's refresh rate. Pass it with --refresh-hz.")
    return float(recorded)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("results", type=Path, help="a folder that run.py wrote")
    parser.add_argument(
        "--refresh-hz", type=float,
        help="the display's refresh rate; the one run.py recorded in device.json if unset",
    )
    args = parser.parse_args()

    folders = sorted(p.parent for p in args.results.glob("*/run.json"))
    # Clear the timelines an earlier analysis wrote before anything here can stop, so none
    # outlives a run this analysis stops on or can't measure. Measured runs get new ones below;
    # an unmeasured run keeps its error in the summary.
    for folder in folders:
        (folder / "timeline.json").unlink(missing_ok=True)
    refresh = 1 / refresh_rate(args.results, args.refresh_hz)
    results = [analyze_run(folder, refresh) for folder in folders]
    check_refresh(results, refresh)
    for folder, result in zip(folders, results):
        result.pop("_gaps", None)
        timeline = result.pop("_timeline", None)
        if timeline is not None:
            (folder / "timeline.json").write_text(json.dumps(timeline) + "\n")
    apps = json.loads((args.results / "apps.json").read_text())
    output = {
        "refresh_ms": 1000 * refresh,
        "sizes": bundle_sizes(apps),
        "summary": summarize(results),
        "runs": results,
    }
    (args.results / "summary.json").write_text(json.dumps(output, indent=2) + "\n")
    print(f"Refresh interval: {1000 * refresh:.2f} ms")
    print("\n## sizes\n")
    for name, size in output["sizes"].items():
        print(f"- {name}: app {size['app_mb']:.1f} MB, executable {size['executable_mb']:.1f} MB, JS {size['javascript_mb']:.2f} MB")
    print_table(output["summary"])
    reordered = [r for r in results if r.get("frames_out_of_order")]
    if reordered:
        print("\n## frames out of time order\n")
        for result in reordered:
            print(f"- {result['folder']}: {result['frames_out_of_order']} dropped inside the scenario's window")


if __name__ == "__main__":
    main()
