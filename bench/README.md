# Benchmark

This folder compares the port with the original React Native library on the same simulator. Both apps run the same inbox example and get the same scripted touches, and their runs are interleaved.

[RESULTS.md](RESULTS.md) has the latest numbers, with the setup they were measured on.

## What's measured

| Measure | How |
| --- | --- |
| Frame times and hitches | The simulator's screen recording writes a frame each time the screen changes. While something moves, the gap between changed frames is how long the app took to put up its next frame. A gap longer than 1.5 refresh intervals is a hitch. Gaps over 250 ms count as the screen resting between gestures. Gaps are exact: each is the difference of two frames' integer timestamps, so none is nudged across a threshold by rounding. The recorder can write a frame out of time order, mostly as it stops; a frame whose time isn't later than every frame before it is dropped, and each run records how many inside its scenario's window were (`frames_out_of_order`). |
| Hitch time | Time lost to hitches, in milliseconds per second of motion: the same ratio Apple's tools report. |
| Launch to content | From the recording: from the first frame of the launch to the first frame that matches the settled first screen and keeps matching. |
| CPU | The app process's CPU time, read from the host with `proc_pid_rusage`, as a percentage of one core over each scenario. The simulator's render server (its `backboardd`) is read the same way and reported beside it, and with it: it composites every app's layers outside the app's process, so work an app hands it, such as drawing a shadow, shows up there. |
| Memory | The app process's physical footprint, the number Xcode's memory gauge shows. |
| Size | The built `.app`, its executable and its JavaScript bundle. |

The scenarios are in [`driver/SwipeBenchUITests/SwipeBench.swift`](driver/SwipeBenchUITests/SwipeBench.swift):

- `idle`: eight seconds with no touches.
- `scroll`: eight flings down the inbox and eight back up.
- `swipe`: rows opened one after another, each closing the last, then a row closed by scrolling.
- `drag`: rows dragged slowly open and closed, so a row has to follow the finger on every frame.

The driver places its touches from SpringBoard's screen, not the app's. Before each gesture, XCUITest snapshots the application its touch belongs to and waits for it to idle. Run against the app under test, that snapshot is a burst of the app's own CPU before every gesture, longer for an app with more on screen to describe. It would be counted in that app's numbers and would space the two apps' gestures differently.

One more scenario, `handoff`, is a check rather than a measure, and runs only when named: a swipe opens a row and another closes it, a vertical drag scrolls the list, and a drag that goes three points up for each one sideways starts the list scrolling before it has gone far enough sideways to swipe, so the list should keep the touch and no row should open. Its recordings show the two apps answering the same touches.

## Running it

1. Build both apps in Release for the simulator. The original's React Native 0.75 shell predates the scene life cycle that apps built with the iOS 27 SDK must adopt, so apply [`original/uiscene-shim.patch`](original/uiscene-shim.patch) first, with `git apply` from `examples/SwipeableListExampleApp`. Build the driver with `xcodebuild build-for-testing` from `driver/`. The Xcode project is generated from `driver/project.yml` with [XcodeGen](https://github.com/yonaskolb/XcodeGen).
2. Run the benchmark. Apps rotate order from run to run, so drift in the machine's load falls on each app alike:

   ```sh
   python3 bench/run.py --device <simulator UDID> --xctestrun <driver>.xctestrun \
     --app original=<original example>.app --app port=<port example>.app --runs 5
   ```

   Each run's recording, samples and driver log land in `bench/results/raw/<time>/`. The run stops if a simulator command hangs (two minutes; ten for booting and installing), or if an app holds an internet socket. Sockets are read in-process with every sample, every 50 ms, and `lsof` lists them a second after launch and again after the touches. `nettop` isn't used: it takes more than a core of its own, which would load the machine being measured.

   On a shared machine, pass `--max-busy <share>`, such as `0.5`. Before the simulator starts and before every run, the benchmark waits until no more than that share of the host's cores were busy over five seconds, as `iostat` measures them, memory pressure is normal and `pmset` records no thermal or performance warning, so a simulator's boot or the previous run can settle first. A reading that can't be taken, such as a `pmset` error, holds too. If the host isn't ready within `--host-patience` seconds, readings included (15 minutes by default, and a finite number of at least ten seconds, one reading's time), the benchmark stops instead of recording skewed numbers, and names what held its last reading. The gate doesn't read the load average: on macOS it counts runnable threads, which a simulator's boot, a browser's renderers or Spotlight can lift into the hundreds while half the cores sit idle. Each run records the load average before and after it, and the gate's reading before it. `python3 -m unittest discover -s bench` tests how the gate reads `iostat` and `pmset`, and that it keeps to its patience.
3. Summarize: `python3 bench/analyze.py bench/results/raw/<time>` prints medians, with each range in brackets, and writes `summary.json`. Hitches are judged against the refresh rate the simulator's device type declares for its screen, which `run.py` records in `device.json`; `--refresh-hz` overrides it, and without either the analyzer stops. It also stops if the median frame gap is more than a tenth shorter than that rate's interval, which means the display refreshes faster. Each run's frame gaps and samples go to `timeline.json` in its folder, and `python3 bench/pauses.py` reads them back: `aside <folder> <scenario> --over <seconds>` gives a scenario's frame measures with the gaps longer than that set aside, a cutoff shorter than the analyzer's 250 ms, and `rows <folder>` gives the `drag` scenario's for each row it drags.
4. Render a side-by-side clip of any two runs with `bench/overlay.py`.

The scripts use Python's standard library, plus Pillow for the clips, and `ffmpeg`.

## Limits

- A simulator isn't a device. The CPU is the Mac's, and frames are composited by the Mac, so absolute numbers are kinder than on a phone. The comparison holds because both apps run in the same place, but device numbers would be the stronger evidence.
- Memory is the app process's own. The render server's CPU is the whole simulator's compositing during the scenario, for whichever app is on screen; nothing else runs in the simulator then, but it isn't split by app.
- Each launch is after the app was terminated, with its files already cached, so it's a warm launch.
- The recording shows changed frames only, so a frame where nothing moved isn't counted as a frame.
- The socket check sees sockets that are open when it samples. A connection opened and closed within one 50 ms interval would be missed. The apps make no network requests, so the check is there to stop the run if that ever changes.
- The host's load average, and with `--max-busy` the share of its cores that were busy, are recorded with every run. Runs taken while the machine was busy aren't comparable with those taken while it was quiet.
