"""Runs the inbox benchmark: the same touches on each app, interleaved, on one simulator.

Each run is one app and one scenario:

1. Every benchmarked app is terminated, and the simulator rests on the home screen.
2. The screen recording starts, then the app is launched with `simctl launch`.
3. After the launch has settled, the gesture driver (an XCUITest bundle) brings the app
   back to the front and plays the scenario's touches, printing a mark at its start and end.
4. Throughout, the app's CPU time, memory footprint and internet sockets are sampled from
   the host, with the CPU time of the simulator's render server, and `lsof` lists the app's
   sockets a second after launch and after the touches; any internet socket stops the benchmark.

Apps rotate order from run to run, so drift in the machine's load falls on each app alike.
`analyze.py` turns the run folders into numbers.

Example:

    python3 bench/run.py --device <udid> --xctestrun <path>.xctestrun \\
        --app original=path/to/Original.app --app port=path/to/Port.app --runs 5
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import math
import os
import plistlib
import re
import selectors
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import host  # noqa: E402
import procstat  # noqa: E402

SCENARIOS = ("idle", "scroll", "swipe", "drag")
# Scenarios run only when named: their recordings are for checking behaviour, not for numbers.
CHECKS = ("handoff",)
LAUNCH_SETTLE_SECONDS = 6.0
HOST_POLL_SECONDS = 15.0
SAMPLE_INTERVAL_SECONDS = 0.05
MARK = re.compile(r"BENCH_MARK (\S+) (\d+\.\d+)")


@dataclasses.dataclass(frozen=True)
class App:
    name: str
    path: Path
    bundle_id: str


class Halt(Exception):
    """Stops the whole benchmark, such as when an app opens a network connection."""


# How long a simctl command may take before the benchmark stops. On a busy Mac a simulator
# command can hang outright; stopping is better than holding the simulator indefinitely.
SIMCTL_TIMEOUT_SECONDS = 120
BOOT_TIMEOUT_SECONDS = 600


def simctl(*args: str, check: bool = True, timeout: float = SIMCTL_TIMEOUT_SECONDS) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(["xcrun", "simctl", *args], check=check, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired as expired:
        raise Halt(f"simctl {args[0]} didn't finish within {timeout:.0f} s") from expired


def wait_for_host(max_busy: float | None, patience: float, when: str) -> host.State | None:
    """Waits until the host is quiet enough to measure on, and returns what it read then.

    The host is ready when no more than `max_busy` of its cores were busy over a short window,
    memory pressure is normal and no thermal or performance warning is recorded. A simulator's
    boot, or the run just finished, can keep the cores busy for a minute or two, so the
    benchmark waits for them to settle.

    The whole wait fits in `patience` seconds. Every probe ends by its deadline, so a ready
    reading was taken within the patience. The first reading starts at once, and `--host-patience`
    gives it at least a reading's time. A later one starts only while a reading's time is left;
    once it isn't, the benchmark stops, naming what held the last reading.
    """
    if max_busy is None:
        return None
    deadline = time.monotonic() + patience
    announced = False
    while True:
        state = host.read(deadline)
        reasons = host.holds(state, max_busy)
        if not reasons:
            return state
        if not announced:
            print(f"Waiting {when}: {'; '.join(reasons)}", flush=True)
            announced = True
        left = deadline - time.monotonic()
        if left < host.READING_SECONDS:
            raise Halt(f"the host wasn't ready within {patience:.0f} s {when}: {'; '.join(reasons)}")
        # Wake after a poll's interval, or with a reading's time left for the last one.
        time.sleep(min(HOST_POLL_SECONDS, left - host.READING_SECONDS))


def share(text: str) -> float:
    value = float(text)
    if not 0 < value <= 1:
        raise argparse.ArgumentTypeError(f"takes a share of the cores from 0 to 1, such as 0.5, not {text}")
    return value


def patience(text: str) -> float:
    """A finite number of seconds, at least one reading's time, so the gate always stops on its own."""
    value = float(text)
    if not (math.isfinite(value) and value >= host.READING_SECONDS):
        raise argparse.ArgumentTypeError(
            f"takes a finite number of seconds, at least {host.READING_SECONDS} for one reading, not {text}"
        )
    return value


def read_app(spec: str) -> App:
    name, _, path = spec.partition("=")
    if not name or not path:
        raise SystemExit(f"--app takes name=path/to/App.app, not {spec!r}")
    app_path = Path(path).resolve()
    with open(app_path / "Info.plist", "rb") as info:
        return App(name, app_path, plistlib.load(info)["CFBundleIdentifier"])


def is_booted(device: str) -> bool:
    devices = json.loads(simctl("list", "devices", "--json").stdout)["devices"]
    return any(d["udid"] == device and d["state"] == "Booted" for runtime in devices.values() for d in runtime)


def describe_device(device: str) -> dict[str, object]:
    """The simulator's model and runtime, and the refresh rate its device type declares for its screen."""
    devices = json.loads(simctl("list", "devices", "--json").stdout)["devices"]
    found = next(((runtime, d) for runtime, entries in devices.items() for d in entries if d["udid"] == device), None)
    if found is None:
        raise SystemExit(f"No simulator has the UDID {device}.")
    runtime, entry = found
    types = json.loads(simctl("list", "devicetypes", "--json").stdout)["devicetypes"]
    bundle = next((t["bundlePath"] for t in types if t["identifier"] == entry.get("deviceTypeIdentifier")), None)
    refresh_hz = None
    if bundle:
        try:
            with open(Path(bundle) / "Contents/Resources/capabilities.plist", "rb") as plist:
                displays = plistlib.load(plist)["capabilities"]["displays"]
            refresh_hz = float(displays[0]["refreshRate"])
        except (OSError, KeyError, IndexError, TypeError, ValueError, plistlib.InvalidFileException):
            refresh_hz = None
    return {
        "udid": device,
        "name": entry["name"],
        "device_type": entry.get("deviceTypeIdentifier"),
        "runtime": runtime,
        "refresh_hz": refresh_hz,
    }


def prepare_device(device: str, apps: list[App], install: bool) -> None:
    simctl("bootstatus", device, "-b", timeout=BOOT_TIMEOUT_SECONDS)
    simctl("ui", device, "appearance", "dark")
    simctl(
        "status_bar", device, "override",
        "--time", "9:41", "--dataNetwork", "wifi", "--wifiMode", "active", "--wifiBars", "3",
        "--cellularMode", "active", "--cellularBars", "4", "--batteryState", "charged", "--batteryLevel", "100",
    )
    if install:
        for app in apps:
            simctl("install", device, str(app.path), timeout=BOOT_TIMEOUT_SECONDS)


def render_server_pid(device: str) -> int | None:
    """The simulator's render server, which composites every app's layers: its backboardd.

    Simulator processes are host processes descended from the device's launchd_sim, whose
    command line names the device. Returns None, with a warning, if it isn't found.
    """
    # The runtime's paths hold spaces, so names come from ucomm, the bare executable name.
    listing = subprocess.run(
        ["ps", "-axo", "pid=,ppid=,ucomm=,command="], check=True, capture_output=True, text=True
    ).stdout
    processes = []
    for line in listing.splitlines():
        fields = line.split(None, 3)
        if len(fields) >= 3:
            processes.append((int(fields[0]), int(fields[1]), fields[2], fields[3] if len(fields) == 4 else ""))
    launchds = [(pid, command) for pid, _, name, command in processes if name == "launchd_sim"]
    roots = [pid for pid, command in launchds if device in command]
    if not roots and len(launchds) == 1:
        # Only one simulator is booted, so its launchd_sim is this device's.
        roots = [launchds[0][0]]
    children: dict[int, list[int]] = {}
    for pid, ppid, _, _ in processes:
        children.setdefault(ppid, []).append(pid)
    descendants: set[int] = set()
    pending = list(roots)
    while pending:
        for child in children.get(pending.pop(), []):
            if child not in descendants:
                descendants.add(child)
                pending.append(child)
    found = [pid for pid, _, name, _ in processes if pid in descendants and name == "backboardd"]
    if len(roots) != 1 or len(found) != 1:
        print(
            f"Warning: couldn't find the simulator's render server ({len(roots)} launchd_sim for the device, "
            f"{len(found)} backboardd under it); its CPU won't be recorded.",
            file=sys.stderr,
        )
        return None
    return found[0]


class Sampler(threading.Thread):
    """Samples a process's CPU time, memory footprint and internet sockets until stopped, with
    the CPU time of the simulator's render server when it's known.

    Each internet socket is recorded once, with the time it was first seen open. Sockets are
    read in-process, every sample, rather than with `nettop`, whose own CPU use (more than a
    core) would load the host the benchmark measures. A socket opened and closed between two
    samples, 50 ms apart, isn't seen.
    """

    def __init__(self, pid: int, render_server: int | None) -> None:
        super().__init__(daemon=True)
        self.pid = pid
        self.render_server = render_server
        self.samples: list[dict[str, float | None]] = []
        self.inet_sockets: list[dict[str, object]] = []
        self._seen_sockets: set[procstat.InetSocket] = set()
        # Not `_stop`: Thread has a method of that name, which join() calls on some Python versions.
        self._stop_event = threading.Event()

    def run(self) -> None:
        while not self._stop_event.is_set():
            try:
                usage = procstat.usage(self.pid)
                sockets = procstat.inet_sockets(self.pid)
            except ProcessLookupError:
                return
            for entry in sockets:
                if entry not in self._seen_sockets:
                    self._seen_sockets.add(entry)
                    self.inet_sockets.append({"t": time.time(), **dataclasses.asdict(entry)})
            render_cpu = None
            if self.render_server is not None:
                try:
                    render_cpu = procstat.usage(self.render_server).cpu_seconds
                except ProcessLookupError:
                    self.render_server = None
            self.samples.append(
                {
                    "t": time.time(),
                    "cpu": usage.cpu_seconds,
                    "footprint": usage.footprint_bytes,
                    "peak": usage.peak_footprint_bytes,
                    "instructions": usage.instructions,
                    "render_cpu": render_cpu,
                }
            )
            self._stop_event.wait(SAMPLE_INTERVAL_SECONDS)

    def stop(self) -> list[dict[str, float | None]]:
        self._stop_event.set()
        self.join()
        return self.samples


def lsof_sockets(pid: int) -> list[str]:
    """The internet sockets a process holds open, as `lsof` lists them, with their addresses."""
    result = subprocess.run(["lsof", "-nP", "-i", "-a", "-p", str(pid)], capture_output=True, text=True, check=False)
    return result.stdout.splitlines()[1:]


class Recording:
    """A simulator screen recording, started and stopped around a run."""

    def __init__(self, device: str, path: Path) -> None:
        self.path = path
        self._process = subprocess.Popen(
            ["xcrun", "simctl", "io", device, "recordVideo", "--codec", "h264", "--force", str(path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        self.started_at = self._wait_for_start()

    def _wait_for_start(self) -> float:
        """Waits up to 30 seconds for the recorder to say it started, without blocking past that."""
        assert self._process.stderr is not None
        stderr = self._process.stderr.fileno()
        deadline = time.monotonic() + 30
        output = b""
        with selectors.DefaultSelector() as selector:
            selector.register(stderr, selectors.EVENT_READ)
            while (remaining := deadline - time.monotonic()) > 0:
                if not selector.select(remaining):
                    continue
                chunk = os.read(stderr, 4096)
                if not chunk:
                    break
                output += chunk
                if b"Recording started" in output:
                    return time.time()
        self._process.kill()
        self._process.wait()
        raise Halt(f"The screen recording never started: {output.decode(errors='replace').strip()!r}")

    def stop(self) -> None:
        self._process.send_signal(signal.SIGINT)
        self._process.wait(timeout=60)
        if not self.path.exists():
            raise Halt(f"The screen recording wasn't written: {self.path}")


def launch(device: str, app: App) -> int:
    output = simctl("launch", device, app.bundle_id).stdout
    match = re.search(rf"{re.escape(app.bundle_id)}: (\d+)", output)
    if not match:
        raise Halt(f"Couldn't read {app.name}'s pid from: {output!r}")
    return int(match.group(1))


def drive(device: str, xctestrun: Path, scenario: str, app: App, results: Path, log: Path) -> tuple[int, dict[str, float]]:
    env = dict(os.environ, TEST_RUNNER_BENCH_BUNDLE_ID=app.bundle_id)
    command = [
        "xcodebuild", "test-without-building",
        "-xctestrun", str(xctestrun),
        "-destination", f"id={device}",
        "-only-testing", f"SwipeBenchUITests/SwipeBench/test{scenario.capitalize()}",
        "-resultBundlePath", str(results),
    ]
    with open(log, "w") as output:
        status = subprocess.run(command, stdout=output, stderr=subprocess.STDOUT, env=env, check=False).returncode
    marks = {name: float(at) for name, at in MARK.findall(log.read_text())}
    return status, marks


def run_once(
    args: argparse.Namespace,
    apps: list[App],
    order: list[App],
    app: App,
    scenario: str,
    index: int,
    folder: Path,
    ready: host.State | None,
) -> dict[str, object]:
    folder.mkdir(parents=True, exist_ok=True)
    for other in apps:
        simctl("terminate", args.device, other.bundle_id, check=False)
    time.sleep(2)

    # Each piece is stopped in a scope of its own, entered only once it has started, so a
    # failure anywhere (including in another piece's stop) still stops the rest.
    recording = Recording(args.device, folder / "screen.mp4")
    try:
        time.sleep(1)
        load_before = os.getloadavg()
        launched_at = time.time()
        render_server = render_server_pid(args.device)
        pid = launch(args.device, app)
        sampler = Sampler(pid, render_server)
        sampler.start()
        try:
            time.sleep(1)
            sockets = lsof_sockets(pid)
            time.sleep(LAUNCH_SETTLE_SECONDS - 1)
            driver_started_at = time.time()
            status, marks = drive(
                args.device, args.xctestrun, scenario, app, folder / "result.xcresult", folder / "xcodebuild.log"
            )
            sockets += lsof_sockets(pid)
        finally:
            samples = sampler.stop()
    finally:
        try:
            recording.stop()
        finally:
            subprocess.run(["rm", "-rf", str(folder / "result.xcresult")], check=False)

    record = {
        "app": app.name,
        "bundle_id": app.bundle_id,
        "scenario": scenario,
        "run": index,
        "order": [other.name for other in order],
        "position": order.index(app),
        "pid": pid,
        "render_server_pid": render_server,
        "recording_started_at": recording.started_at,
        "launched_at": launched_at,
        "driver_started_at": driver_started_at,
        "marks": marks,
        "driver_status": status,
        "load_average": {"before": load_before, "after": os.getloadavg()},
        # What the host gate read just before this run, when the benchmark was given --max-busy.
        "host": dataclasses.asdict(ready) if ready else None,
        "sockets": sockets,
        "inet_sockets": sampler.inet_sockets,
    }
    (folder / "run.json").write_text(json.dumps(record, indent=2) + "\n")
    (folder / "samples.json").write_text(json.dumps(samples) + "\n")
    if sockets or sampler.inet_sockets:
        raise Halt(f"{app.name} opened an internet socket during {folder.name}: {sockets or sampler.inet_sockets}")
    return record


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--device", required=True, help="the simulator's UDID")
    parser.add_argument("--xctestrun", required=True, type=Path, help="the gesture driver's .xctestrun file")
    parser.add_argument("--app", action="append", required=True, help="name=path/to/App.app, once per app")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument(
        "--scenarios",
        default=",".join(SCENARIOS),
        help=f"comma-separated, from {', '.join(SCENARIOS)}, or the check {', '.join(CHECKS)} (default: %(default)s)",
    )
    parser.add_argument("--out", type=Path, default=Path("bench/results/raw") / time.strftime("%Y%m%d-%H%M%S"))
    parser.add_argument("--no-install", dest="install", action="store_false", help="use the apps already installed")
    parser.add_argument(
        "--max-busy",
        type=share,
        help="before the simulator starts and before every run, wait until no more than this share of the host's "
        f"cores (0 to 1) were busy over {host.WINDOW_SECONDS} s, memory pressure is normal and no thermal warning "
        "is recorded",
    )
    parser.add_argument(
        "--host-patience",
        type=patience,
        default=900.0,
        help="seconds to wait for the host, readings included, before stopping (default: %(default).0f)",
    )
    args = parser.parse_args()

    apps = [read_app(spec) for spec in args.app]
    scenarios = [name for name in args.scenarios.split(",") if name]
    unknown = set(scenarios) - set(SCENARIOS) - set(CHECKS)
    if unknown:
        raise SystemExit(f"Unknown scenarios: {', '.join(sorted(unknown))}")
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "apps.json").write_text(
        json.dumps([{"name": a.name, "path": str(a.path), "bundle_id": a.bundle_id} for a in apps], indent=2) + "\n"
    )
    # The analyzer judges hitches by the refresh rate recorded here.
    (args.out / "device.json").write_text(json.dumps(describe_device(args.device), indent=2) + "\n")
    wait_for_host(args.max_busy, args.host_patience, "before the simulator starts")
    # A simulator this run boots is shut down when it ends, so it doesn't keep running idle.
    booted_here = not is_booted(args.device)
    try:
        prepare_device(args.device, apps, args.install)
        for index in range(args.runs):
            for position, scenario in enumerate(scenarios):
                # Each scenario's order rotates from one repetition to the next, and scenarios
                # start from different apps, so no app always goes first in a scenario.
                shift = (index + position) % len(apps)
                order = apps[shift:] + apps[:shift]
                for app in order:
                    folder = args.out / f"{index:02d}-{scenario}-{app.name}"
                    ready = wait_for_host(args.max_busy, args.host_patience, f"before {folder.name}")
                    record = run_once(args, apps, order, app, scenario, index, folder, ready)
                    print(
                        f"{folder.name}: driver exit {record['driver_status']}, marks {sorted(record['marks'])}, "
                        f"load {record['load_average']['before'][0]:.0f}"
                        + (f", cores {ready.cpu_busy:.0%} busy" if ready and ready.cpu_busy is not None else ""),
                        flush=True,
                    )
    finally:
        # Every app is stopped and the simulator shut down even if one of these steps hangs.
        for app in apps:
            try:
                simctl("terminate", args.device, app.bundle_id, check=False)
            except Halt as halt:
                print(f"While stopping: {halt}", file=sys.stderr)
        if booted_here:
            simctl("shutdown", args.device, check=False)


if __name__ == "__main__":
    try:
        main()
    except Halt as halt:
        print(f"Stopped: {halt}", file=sys.stderr)
        sys.exit(2)
