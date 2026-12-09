# Results: December 5, 2026

These numbers compare the port, built on version 0.3.0 of [NitroUI](https://github.com/margelo/nitro-ui), the framework from Marc Rousavy ([@mrousavy](https://x.com/mrousavy)) and Mike Grabowski ([@grabbou](https://x.com/grabbou)), with the original [react-native-swipeable-list](https://github.com/esthor/react-native-swipeable-list). Both run the same inbox example and get the same scripted touches, on one Mac's iOS simulator. Each app ran each scenario five times, and the two apps' runs were interleaved. Every figure is a median over the five runs, with the range in brackets where it's given. [`summary.json`](results/2026-12-05/summary.json) holds every run's numbers, and each run's folder beside it holds that run's `timeline.json`: its frame gaps and its CPU and memory samples. Where the text compares with November 30, that's an earlier set on a pre-release build of the framework, which isn't published here.

- **Swiping:** the port keeps up with the display where the original drops frames. A run of swipes has 2 hitches against the original's 22, and 3.2 ms of hitches per second of motion against 129.1. Nineteen frames in 20 arrive within 20.0 ms in the port, against 22.9 ms in the original.
- **Dragging:** each run drags two rows slowly open and closed. On the second row, the port has 1 hitch against the original's 25, and 19 frames in 20 arrive within 20.0 ms against 33.3 ms. On the first row, both apps' screens paused partway through the drags in every run, and each app has 6 hitches there. Over all four drags it's 7 hitches against 28. [Dragging](#dragging) has both rows.
- **CPU:** the app's own CPU is 5.5 times lower when swiping, 3.5 times when dragging and 3.1 times when scrolling. Counting the simulator's render server too, which composites each app's layers outside the app's process, it's 2.6 times lower when swiping, 1.7 times when scrolling and 1.5 times when dragging.
- **Memory:** 3 to 3.7 times lower in every scenario, for example 31 MB against 110 MB when swiping.
- **Launch:** the first screen settles in about the same time, 0.58 s against 0.57 s, but the port spends 2.7 times less CPU getting there and holds 5 times less memory afterwards.
- **Scrolling:** close to even on frames, with the original slightly ahead: 81 hitches against 89 once the pauses between flings are set aside. The [scrolling](#scrolling) section explains the table's longer frames.
- **Size:** the port's app is larger, 20.6 MB against 14.0 MB.

## At a glance

| Scenario | Measure | Original (React Native) | Port | Change |
| --- | --- | --- | --- | --- |
| Swipe rows open and closed | Frames per second while moving | 52.3 | 61.8 | 1.18× higher |
|  | Frame time, 95th percentile (ms) | 22.9 | 20.0 | 1.15× lower |
|  | Hitches per run | 22 | 2 | 20 fewer |
|  | App CPU (% of one core) | 22 | 4 | 5.5× lower |
|  | App and render server CPU (% of one core) | 29 | 11 | 2.6× lower |
|  | Peak memory (MB) | 110 | 31 | 3.6× lower |
| Drag a row slowly, all four drags | Frames per second while moving | 50.5 | 53.1 | 1.05× higher |
|  | Frame time, 95th percentile (ms) | 33.3 | 21.7 | 1.54× lower |
|  | Hitches per run | 28 | 7 | 21 fewer |
|  | App CPU (% of one core) | 14 | 4 | 3.5× lower |
|  | App and render server CPU (% of one core) | 26 | 18 | 1.49× lower |
|  | Peak memory (MB) | 110 | 30 | 3.7× lower |
| Drag, the second row's two drags | Frames per second while moving | 53.1 | 59.9 | 1.13× higher |
|  | Frame time, 95th percentile (ms) | 33.3 | 20.0 | 1.67× lower |
|  | Hitches per run | 25 | 1 | 24 fewer |
| Scroll the list, pauses set aside | Frames per second while moving | 56.4 | 55.9 | about the same |
|  | Frame time, 95th percentile (ms) | 25.0 | 26.7 | 1.07× higher |
|  | Hitches per run | 81 | 89 | 8 more |
|  | App CPU (% of one core) | 19 | 6 | 3.1× lower |
|  | App and render server CPU (% of one core) | 32 | 19 | 1.74× lower |
|  | Peak memory (MB) | 106 | 36 | 3.0× lower |
| Sit idle | App and render server CPU (% of one core) | 0.69 | 0.18 | both near zero |
|  | Peak memory (MB) | 103 | 29 | 3.5× lower |
| Launch, all 40 runs | Launch to the settled first screen (s) | 0.57 | 0.58 | about the same |
|  | CPU time to get there (s) | 1.38 | 0.51 | 2.7× lower |
|  | Memory once there (MB) | 91 | 18 | 5.0× lower |

> **Load can move the frame and hitch numbers.** The Mac was busier than on November 30; [load on the Mac](#load-on-the-mac) says what else ran. A frame that misses its refresh because another process held a core counts as a hitch, so contention can raise either app's hitches and frame times. CPU time and memory are each app's own in-process figures, and the render server's are its own, which the kernel keeps for each process, so other processes' work doesn't add to them.

In the Change column, "about the same" means the two are within 5% of each other, and "same" that they match at the precision shown.

The display refreshes at 60 Hz, yet the port's frame rate while swiping is a little over 60. The recording's frame timestamps jitter around the refresh, and about one of the port's swiping gaps in six is shorter than 15 ms, so a run that changes the screen on every refresh can average slightly more than 60 frames a second.

## Setup

- **Mac:** MacBook Pro with an Apple M1 Max (10 cores) and 64 GB, on macOS 27.2.1 with Xcode 27.2.
- **Simulator:** iPhone 17 Pro on iOS 27.2 (24B8117). Its screen refreshes at 60 Hz.
- **The original:** the example app of [react-native-swipeable-list](https://github.com/esthor/react-native-swipeable-list) at [`e6fde57`](https://github.com/esthor/react-native-swipeable-list/commit/e6fde57), on React Native 0.75.2, built for Release, as on November 30. Its iOS shell gained a scene delegate so that it runs on iOS 27; [`original/uiscene-shim.patch`](original/uiscene-shim.patch) is the whole change. Its JavaScript and the library are unchanged.
- **The port:** this repository's example app, built for Release on NitroUI 0.3.0. It was measured before the package took its `@esthor` scope, which changed only the package's name where it's declared and imported.
- **The benchmark:** recorded and analyzed with this repository's [`bench/`](README.md). Its `analyze.py` drops frames whose recorded times go backwards. In this set that touched one run, a swipe run of the original: 8 frames came out of time order inside its scenario's window, and one of them had left a gap of −8.3 s that inflated that run's frame rate and hitch time. The scenarios are described in [the benchmark's README](README.md#whats-measured).
- **The runs:** a warm-up pass of `swipe`, `scroll` and `drag` for each app, which isn't counted, and then the measured set: five runs of each of the four scenarios for each app, 40 runs in all. The set started only after a warm-up in which every launch reached its first screen within 5 s. Each run launches its app fresh, and the apps take turns going first. With `--max-busy 0.5`, each run waited until no more than half of the Mac's cores were busy. The measured set ran from 17:56:13 to 18:43:02 UTC.

## Load on the Mac

The Mac wasn't idle, and it was busier than on November 30. It has 10 cores. On macOS the load average counts runnable threads, which can reach the hundreds while half the cores sit idle, so the benchmark gates each run on the share of cores that are busy instead ([how](README.md#running-it)).

- **Share of the cores busy just before each run, as the gate read it:** median 48%, range 45% to 50%.
- **Load average (1 minute) as each run's recording started:** median 85.7, range 34.4 to 140.9.
- **A 30-second `top` look just before the measured set (one sample a second):** load averages of 99 to 120, with 46% to 60% of the cores busy.
- **Runnable threads, counted each minute through the set:** median 84, range 21 to 186 in the minutes while runs ran. In one minute while the gate held, it reached 722, with about 92 of a web browser's renderer processes running. Before the simulator booted, it was 19 to 47. Most of the runnable threads during the set belonged to the simulated iPhone's own services.
- **Other work on the Mac during the set:** two CI jobs, a Swift package build from 17:58:15 to 18:01:03 UTC and a headless-browser check from 18:01:15 to 18:08:34 UTC, overlapped both apps' first scrolling runs. The gate held the next runs twice while they ran, from 17:58:46 to 18:02:56 and from 18:03:54 to 18:10:04. Every swiping and dragging run started after the last of them ended. Leaving out the two scrolling runs they overlapped moves none of the scrolling medians of frame rate, 95th-percentile frame time, hitches, hitch time, CPU or memory by more than 3%. Command-line GitHub reads ran during the fourth scrolling runs, and a load sampler and command-line tools ran in most minutes.
- **Before the set:** booting the simulator took 15 seconds, and the warm-up started about ten minutes after it. CI jobs and a scheduled compiler build ran during the warm-up.

These are the processes outside the benchmark that used more than a fifth of a core in any of the `top` samples. `top` lists the 25 busiest processes in each sample. The `top` log itself isn't published, because it lists everything running on the Mac, and the processes that aren't part of macOS are named here by kind.

| Process | Samples over a fifth of a core (of 29) | Median when listed (% of one core) | Peak (% of one core) |
| --- | --- | --- | --- |
| WindowServer | 29 | 72 | 74 |
| fseventsd | 29 | 40 | 46 |
| kernel_task | 29 | 29 | 32 |
| MenuBarAgent | 3 | 27 | 35 |
| com.apple.MapKit | 1 | 30 | 30 |
| bird | 1 | 11 | 22 |
| PerfPowerServices | 1 | 14 | 20 |
| A web browser's renderer processes | 1 | 8 | 59 |
| Another app's renderer process | 1 | 19 | 31 |

## Scrolling

In the full scrolling table below, both apps show a longest frame of about 250 ms, and the port shows more hitches than the original. The analyzer counts a gap of up to 250 ms as a frame and treats a longer one as the screen at rest. The driver flings the list eight times down and eight times up. Two kinds of long gap fall under the cutoff:

- In the first five seconds of every scrolling run, both apps' screens paused 4 to 9 times, for 100 to 250 ms each time. Why they pause hasn't been established. Both apps pause at the same point in the script.
- After the first five seconds, the port has 2 to 4 gaps a run of 232 to 250 ms. The original has one gap over 100 ms across its five runs, of 122 ms. On November 30, about half of the port's pauses between flings fell under the cutoff in the same way, and none of the original's did.

The table sets aside gaps over 200 ms. The longest gap left in any scrolling run of either app is 200 ms, from the pauses in the first five seconds. On November 30, with gaps set aside the same way, it was 118 ms, and the original's longest scrolling frame was 73 ms. `python3 bench/pauses.py aside bench/results/2026-12-05 scroll --over 0.2` computes it from each run's `timeline.json`, with the analyzer's frame and hitch rules.

| Measure | Original (React Native) | Port | Change |
| --- | --- | --- | --- |
| Frames per second while moving | 56.4 (55.9–56.6) | 55.9 (55.0–56.1) | about the same |
| Frame time, 95th percentile (ms) | 25.0 (23.3–26.7) | 26.7 (25.0–30.0) | 1.07× higher |
| Frame time, 99th percentile (ms) | 38.9 (38.3–40.0) | 43.1 (38.3–47.7) | 1.11× higher |
| Longest frame (ms) | 183 (155–200) | 185 (118–200) | about the same |
| Hitches | 81 (69–86) | 89 (86–97) | 8 more |
| Hitch time (ms per s of motion) | 63.0 (58.6–72.3) | 73.6 (67.3–87.5) | 1.17× higher |
| Gaps set aside | 3 (3–6) | 6 (5–8) | 3 more |

With the pauses set aside, scrolling is close to even, and the original is slightly ahead on hitches. The port's CPU and memory are still lower while scrolling: 19% of a core against 32% for the app and render server together, and 36 MB against 106 MB.

## Dragging

The driver drags two rows in turn, each one slowly 200 points open and then closed, so a run has four drags. On November 30, no dragging frame took longer than 45 ms in either app.

On December 5, both apps' screens paused partway through both of the first row's drags, in every run: gaps of 67 to 250 ms, and in most runs a stop longer than 250 ms, which the analyzer counts as a rest. Why hasn't been established. Both apps pause at the same points in the script. On the first row, the two apps have the same number of hitches, and the port's frame rate and hitch time are a little worse:

| Measure | Original (React Native) | Port | Change |
| --- | --- | --- | --- |
| Frames per second while moving | 48.3 (40.3–52.4) | 45.3 (41.4–46.5) | 1.07× lower |
| Frame time, 95th percentile (ms) | 21.7 (20.0–35.0) | 21.7 (21.7–28.8) | same |
| Frame time, 99th percentile (ms) | 147.5 (94.9–227.0) | 194.5 (177.1–227.1) | 1.32× higher |
| Longest frame (ms) | 230 (217–250) | 247 (215–250) | 1.07× higher |
| Hitches | 6 (3–15) | 6 (6–7) | same |
| Hitch time (ms per s of motion) | 190.4 (132.7–332.8) | 251.9 (230.5–303.9) | 1.32× higher |

On the second row, the port's longest frame in any run is 33 ms. The original has gaps of 83 to 165 ms in four of its five runs, and 19 frames in 20 within 33.3 ms against the port's 20.0 ms:

| Measure | Original (React Native) | Port | Change |
| --- | --- | --- | --- |
| Frames per second while moving | 53.1 (49.1–53.9) | 59.9 (59.5–60.1) | 1.13× higher |
| Frame time, 95th percentile (ms) | 33.3 (26.8–35.7) | 20.0 (20.0–21.7) | 1.67× lower |
| Frame time, 99th percentile (ms) | 44.6 (35.0–53.9) | 21.7 (21.7–24.8) | 2.1× lower |
| Longest frame (ms) | 113 (37–165) | 32 (23–33) | 3.6× lower |
| Hitches | 25 (10–35) | 1 (0–1) | 24 fewer |
| Hitch time (ms per s of motion) | 113.0 (102.3–186.1) | 4.2 (0.0–4.7) | 26.7× lower |

`python3 bench/pauses.py rows bench/results/2026-12-05` computes both rows' tables from each run's `timeline.json`. It splits each run into its four drags wherever the analyzer counts 0.8 s or more in a row as rest, as it does in the driver's waits after each drag, and the first two drags are the first row's. The at-a-glance table and the full table count all four drags.

## Size

| App | .app (MB) | Executable (MB) | JavaScript (MB) |
| --- | --- | --- | --- |
| Original (React Native) | 14.0 | 8.3 | 1.34 |
| Port | 20.6 | 20.6 | 0.04 |

The port's app is 47% larger. Almost all of it is the one executable, with no separate frameworks beside it. On November 30, on the pre-release build, the port's app was 18.2 MB.

## Limits

- A simulator isn't a phone. The CPU is the Mac's, and the Mac composites the frames, so absolute numbers are kinder than on a device. The comparison holds because both apps run in the same place, but device numbers would be stronger evidence. The [benchmark's README](README.md#limits) lists its other limits.
- The Mac was busy, as [load on the Mac](#load-on-the-mac) describes. Two CI jobs overlapped the first scrolling run of each app.
- In both apps, the first row's drags and the first five seconds of scrolling paused for up to 250 ms at a time, and the cause hasn't been established. The [dragging](#dragging) and [scrolling](#scrolling) sections compare them with November 30 and show where they fall.
- Each launch is warm: the app had been terminated, with its files already cached.
- The original is React Native 0.75.2. A comparison with a modernized React Native version of the original isn't here yet.

## Every measure

### Swipe rows open and closed (`swipe`)

Median (range) over the runs: Original (React Native) 5, Port 5.

| Measure | Original (React Native) | Port | Change |
| --- | --- | --- | --- |
| Frames per second while moving | 52.3 (51.9–53.5) | 61.8 (60.4–61.9) | 1.18× higher |
| Frame time, median (ms) | 16.7 (16.7–16.7) | 16.7 (16.7–16.7) | same |
| Frame time, 95th percentile (ms) | 22.9 (21.7–30.0) | 20.0 (20.0–20.0) | 1.15× lower |
| Frame time, 99th percentile (ms) | 85.0 (84.4–85.0) | 23.3 (21.7–23.3) | 3.6× lower |
| Longest frame (ms) | 152 (100–172) | 35 (32–35) | 4.3× lower |
| Hitches | 22 (20–28) | 2 (1–3) | 20 fewer |
| Hitch time (ms per s of motion) | 129.1 (114.2–141.1) | 3.2 (2.0–5.2) | 40.8× lower |
| App CPU (% of one core) | 22 (22–22) | 4 (4–4) | 5.5× lower |
| Render server CPU (% of one core) | 7 (6–8) | 7 (6–9) | same |
| App and render server CPU (% of one core) | 29 (28–30) | 11 (10–13) | 2.6× lower |
| Peak memory footprint (MB) | 110 (110–110) | 31 (31–31) | 3.6× lower |
| Launch to content (s) | 0.58 (0.55–0.60) | 0.60 (0.56–0.62) | about the same |
| Launch CPU time (s) | 1.40 (1.37–1.40) | 0.51 (0.51–0.53) | 2.7× lower |
| Memory after launch (MB) | 92 (91–92) | 18 (18–18) | 5.1× lower |

### Scroll the list (`scroll`)

Median (range) over the runs: Original (React Native) 5, Port 5.

| Measure | Original (React Native) | Port | Change |
| --- | --- | --- | --- |
| Frames per second while moving | 54.7 (54.3–55.3) | 53.2 (53.0–53.9) | about the same |
| Frame time, median (ms) | 16.7 (16.7–16.7) | 16.7 (16.7–16.7) | same |
| Frame time, 95th percentile (ms) | 25.0 (23.3–26.7) | 29.8 (29.4–31.7) | 1.19× higher |
| Frame time, 99th percentile (ms) | 47.1 (38.9–50.0) | 51.7 (50.0–51.7) | 1.10× higher |
| Longest frame (ms) | 247 (215–250) | 250 (247–250) | about the same |
| Hitches | 84 (75–89) | 95 (94–102) | 11 more |
| Hitch time (ms per s of motion) | 91.7 (80.9–97.1) | 115.0 (104.9–118.9) | 1.25× higher |
| App CPU (% of one core) | 19 (18–19) | 6 (6–6) | 3.1× lower |
| Render server CPU (% of one core) | 14 (13–14) | 13 (11–13) | 1.09× lower |
| App and render server CPU (% of one core) | 32 (31–33) | 19 (17–19) | 1.74× lower |
| Peak memory footprint (MB) | 106 (105–106) | 36 (35–36) | 3.0× lower |
| Launch to content (s) | 0.58 (0.55–0.61) | 0.56 (0.56–0.63) | about the same |
| Launch CPU time (s) | 1.38 (1.37–1.42) | 0.51 (0.50–0.53) | 2.7× lower |
| Memory after launch (MB) | 91 (91–92) | 18 (18–18) | 5.0× lower |

### Drag a row slowly (`drag`)

Median (range) over the runs: Original (React Native) 5, Port 5.

| Measure | Original (React Native) | Port | Change |
| --- | --- | --- | --- |
| Frames per second while moving | 50.5 (47.2–51.9) | 53.1 (51.3–53.7) | 1.05× higher |
| Frame time, median (ms) | 16.7 (16.7–16.7) | 16.7 (16.7–16.7) | same |
| Frame time, 95th percentile (ms) | 33.3 (30.7–35.0) | 21.7 (20.0–23.2) | 1.54× lower |
| Frame time, 99th percentile (ms) | 96.9 (36.4–205.3) | 117.4 (72.4–143.5) | 1.21× higher |
| Longest frame (ms) | 230 (217–250) | 247 (215–250) | 1.07× higher |
| Hitches | 28 (20–44) | 7 (6–7) | 21 fewer |
| Hitch time (ms per s of motion) | 163.8 (132.0–216.0) | 118.2 (109.3–142.9) | 1.39× lower |
| App CPU (% of one core) | 14 (14–14) | 4 (4–4) | 3.5× lower |
| Render server CPU (% of one core) | 13 (9–16) | 14 (10–17) | 1.07× higher |
| App and render server CPU (% of one core) | 26 (23–29) | 18 (14–20) | 1.49× lower |
| Peak memory footprint (MB) | 110 (110–110) | 30 (30–30) | 3.7× lower |
| Launch to content (s) | 0.57 (0.55–0.59) | 0.59 (0.56–1.42) | about the same |
| Launch CPU time (s) | 1.39 (1.37–1.39) | 0.51 (0.50–0.53) | 2.7× lower |
| Memory after launch (MB) | 91 (91–91) | 18 (18–18) | 5.0× lower |

### Sit idle (`idle`)

Median (range) over the runs: Original (React Native) 5, Port 5.

| Measure | Original (React Native) | Port | Change |
| --- | --- | --- | --- |
| Hitches | 0 (0–0) | 0 (0–0) | same |
| App CPU (% of one core) | 0.64 (0.14–0.86) | 0.16 (0.01–0.93) | both near zero |
| Render server CPU (% of one core) | 0.03 (0.02–0.05) | 0.02 (0.01–0.03) | both near zero |
| App and render server CPU (% of one core) | 0.69 (0.16–0.91) | 0.18 (0.03–0.96) | both near zero |
| Peak memory footprint (MB) | 103 (102–103) | 29 (29–29) | 3.5× lower |
| Launch to content (s) | 0.56 (0.55–0.58) | 0.56 (0.55–0.60) | same |
| Launch CPU time (s) | 1.38 (1.37–1.40) | 0.51 (0.49–0.52) | 2.7× lower |
| Memory after launch (MB) | 91 (91–92) | 18 (18–18) | 5.0× lower |

## Reproducing it

[The benchmark's README](README.md#running-it) explains how to build both apps and the driver, run the benchmark, and analyze the runs. `python3 bench/analyze.py <runs folder>` writes a `summary.json` like the one here and a `timeline.json` for each run, and `bench/overlay.py` renders a side-by-side clip of any two runs.

The screen recordings aren't published, so `analyze.py` can't be run again from this folder. The tables that set pauses aside or split the drags by row can be: these two commands print them from the published timelines.

```sh
python3 bench/pauses.py aside bench/results/2026-12-05 scroll --over 0.2
python3 bench/pauses.py rows bench/results/2026-12-05
```
