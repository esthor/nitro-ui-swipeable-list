"""Frame measures from the timelines that analyze.py writes, with long gaps set aside or the drags split by row.

analyze.py counts every gap of up to `IDLE_GAP` (250 ms) between changed frames as a frame.
When a scenario's screen pauses for less than that, the pause counts as one long frame. This
script recomputes the frame measures two ways that show where such pauses fall:

- `aside`: a scenario's frame measures with gaps over a shorter cutoff set aside.
- `rows`: the `drag` scenario's frame measures for each row it drags. The driver drags each
  row open and then closed, holding still for 0.3 s and then waiting 0.8 s after each drag,
  so a run splits into its drags wherever the analyzer counts at least 0.8 s in a row as rest,
  and each row has two drags.

Both read a results folder's `summary.json`, for which run is which app and scenario, and
each measured run's `timeline.json`. Frame rate, percentiles, hitches and hitch time follow
analyze.py's rules. Each prints medians over the runs, with each range in brackets.

    python3 bench/pauses.py aside bench/results/2026-12-05 scroll --over 0.2
    python3 bench/pauses.py rows bench/results/2026-12-05
"""

from __future__ import annotations

import argparse
import json
import statistics
from pathlib import Path

import analyze

# The driver's wait after each drag, in seconds, and the number of drags for each row.
DRAG_REST = 0.8
DRAGS_PER_ROW = 2
# Key, label and digits shown.
MEASURES = (
    ("motion_fps", "frames per second in motion", 1),
    ("frame_ms_p95", "frame time p95 (ms)", 1),
    ("frame_ms_p99", "frame time p99 (ms)", 1),
    ("frame_ms_max", "frame time max (ms)", 0),
    ("hitches", "hitches", 0),
    ("hitch_ms_per_s", "hitch time (ms per s)", 1),
)


def measures(gaps: list[float], refresh: float) -> dict[str, float]:
    """analyze.py's frame measures for a list of frame gaps, in seconds."""
    hitches = [gap for gap in gaps if gap > 1.5 * refresh]
    motion = sum(gaps)
    return {
        "motion_fps": len(gaps) / motion,
        "frame_ms_p95": 1000 * analyze.percentile(gaps, 0.95),
        "frame_ms_p99": 1000 * analyze.percentile(gaps, 0.99),
        "frame_ms_max": 1000 * max(gaps),
        "hitches": len(hitches),
        "hitch_ms_per_s": 1000 * sum(gap - refresh for gap in hitches) / motion,
    }


def set_aside(gaps: list[float], over: float, refresh: float) -> dict[str, float]:
    """The frame measures of the gaps up to `over` seconds, and how many were set aside."""
    kept = [gap for gap in gaps if gap <= over]
    if not kept:
        raise SystemExit(f"No frame gap is {1000 * over:g} ms or shorter.")
    return {**measures(kept, refresh), "set_aside": len(gaps) - len(kept)}


def drags(gaps: list[tuple[float, float]], rest: float = DRAG_REST) -> list[list[float]]:
    """A run's (time, gap) pairs, split into drags wherever at least `rest` seconds in a row are rest.

    analyze.py leaves out the gaps over `IDLE_GAP` as rest. A frame's gap ends at its time, so
    the rest before a frame runs from the time of the frame kept before it to the start of its
    own gap.
    """
    split: list[list[float]] = []
    previous = None
    for when, gap in gaps:
        if previous is None or when - gap - previous >= rest:
            split.append([])
        split[-1].append(gap)
        previous = when
    return split


def by_row(gaps: list[tuple[float, float]], rest: float = DRAG_REST) -> list[list[float]]:
    """A drag run's frame gaps for each row, in the order the driver dragged them."""
    split = drags(gaps, rest)
    if not split or len(split) % DRAGS_PER_ROW:
        raise ValueError(f"splits into {len(split)} drags, not {DRAGS_PER_ROW} for each row")
    return [sum(split[i:i + DRAGS_PER_ROW], []) for i in range(0, len(split), DRAGS_PER_ROW)]


def timelines(results: Path, scenario: str) -> dict[str, list[tuple[str, dict[str, object]]]]:
    """Each app's measured runs of a scenario: the folder's name and its timeline."""
    summary = json.loads((results / "summary.json").read_text())
    runs: dict[str, list[tuple[str, dict[str, object]]]] = {}
    for run in summary["runs"]:
        if run["scenario"] != scenario or "error" in run or run["driver_status"] != 0:
            continue
        path = results / run["folder"] / "timeline.json"
        if not path.exists():
            raise SystemExit(f"{path} is missing; analyze.py writes it for each measured run.")
        timeline = json.loads(path.read_text())
        if any(gap <= 0 for _, gap in timeline["gaps"]):
            raise SystemExit(f"{path} has a frame gap at or under zero; analyze it again with this analyze.py.")
        runs.setdefault(str(run["app"]), []).append((str(run["folder"]), timeline))
    if not runs:
        raise SystemExit(f"{results / 'summary.json'} has no measured {scenario} runs.")
    return runs


def stats(values: list[float]) -> dict[str, float]:
    return {"median": statistics.median(values), "min": min(values), "max": max(values)}


def table(title: str, per_app: dict[str, list[dict[str, float]]], rows: tuple[tuple[str, str, int], ...]) -> str:
    names = sorted(per_app)
    counts = ", ".join(f"{name}: {len(per_app[name])} runs" for name in names)
    lines = [f"## {title} ({counts})", "", "| metric | " + " | ".join(names) + " |", "| --- |" + " --- |" * len(names)]
    for key, label, digits in rows:
        cells = []
        for name in names:
            s = stats([run[key] for run in per_app[name]])
            cells.append(f"{s['median']:.{digits}f} ({s['min']:.{digits}f}–{s['max']:.{digits}f})")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    aside = commands.add_parser("aside", help="a scenario's frame measures with gaps over a cutoff set aside")
    aside.add_argument("results", type=Path, help="a folder with analyze.py's summary.json and timelines")
    aside.add_argument("scenario", help="such as scroll")
    aside.add_argument("--over", type=float, default=0.2, help="set aside gaps longer than this, in seconds (0.2)")
    rows = commands.add_parser("rows", help="the drag scenario's frame measures for each dragged row")
    rows.add_argument("results", type=Path, help="a folder with analyze.py's summary.json and timelines")
    args = parser.parse_args()

    if args.command == "aside":
        if not 0 < args.over <= analyze.IDLE_GAP:
            raise SystemExit(f"--over must be more than 0 and at most {analyze.IDLE_GAP:g} s, the analyzer's own cutoff.")
        per_app = {
            app: [set_aside([gap for _, gap in t["gaps"]], args.over, t["refresh_ms"] / 1000) for _, t in runs]
            for app, runs in timelines(args.results, args.scenario).items()
        }
        print(table(f"{args.scenario}, gaps over {1000 * args.over:g} ms set aside", per_app, MEASURES + (("set_aside", "gaps set aside", 0),)))
        return

    per_row: dict[int, dict[str, list[dict[str, float]]]] = {}
    for app, runs in timelines(args.results, "drag").items():
        for folder, t in runs:
            try:
                split = by_row(t["gaps"])
            except ValueError as error:
                raise SystemExit(f"{folder} {error}.") from error
            for row, gaps in enumerate(split, 1):
                per_row.setdefault(row, {}).setdefault(app, []).append(measures(gaps, t["refresh_ms"] / 1000))
    ordinals = ("first", "second", "third", "fourth")
    print("\n\n".join(
        table(f"drag, the {ordinals[row - 1] if row <= len(ordinals) else f'number {row}'} row dragged", per_row[row], MEASURES)
        for row in sorted(per_row)
    ))


if __name__ == "__main__":
    main()
