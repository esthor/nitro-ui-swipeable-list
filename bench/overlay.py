"""Renders two benchmark runs side by side, with live metrics beside each screen.

Each side plays its own recording from the same moment of the scenario (or, with
`--launch`, from the moment its launch began), and its panel shows what the analyzer
measured at that instant: frames per second while the screen moves (the last motion's
rate, in grey, while it's still), a strip of recent frame times with hitches in red, the
count of hitches so far, CPU as a percentage of one core, and memory footprint.
A side whose recording ends before the clip does keeps its last CPU and memory readings,
marked as held, rather than going blank.

Example:

    python3 bench/overlay.py results/<stamp>/00-scroll-original results/<stamp>/00-scroll-port \\
        --title "Fast scrolling" --left-name "React Native" --right-name "The port" -o scroll.mp4
"""

from __future__ import annotations

import argparse
import bisect
import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT, FPS = 1920, 1080, 60
SCREEN_H = 900
SCREEN_TOP = 112
GAP = 40
PANEL_W = 420
BACKGROUND = (11, 11, 15)
TEXT = (242, 242, 247)
MUTED = (142, 142, 147)
GRID = (58, 58, 60)
HITCH = (255, 69, 58)
# The frame rate shows as idle once the screen hasn't changed for this long.
IDLE_AFTER = 0.25
FONT = "/System/Library/Fonts/SFNS.ttf"
MONO = "/System/Library/Fonts/SFNSMono.ttf"


def font(size: int, mono: bool = False, bold: bool = False) -> ImageFont.FreeTypeFont:
    face = ImageFont.truetype(MONO if mono else FONT, size)
    if bold:
        try:
            face.set_variation_by_name("Bold")
        except (OSError, ValueError):
            pass
    return face


def color(hex_value: str) -> tuple[int, int, int]:
    value = hex_value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


@dataclass
class Side:
    folder: Path
    name: str
    detail: str
    accent: tuple[int, int, int]
    start: float = 0.0
    gap_times: list[float] = field(default_factory=list)
    gaps: list[float] = field(default_factory=list)
    usage_times: list[float] = field(default_factory=list)
    cpu: list[float] = field(default_factory=list)
    cpu_label: str = "CPU, % of one core"
    memory: list[float] = field(default_factory=list)
    launch: dict[str, float] | None = None
    window: tuple[float, float] = (0.0, 0.0)
    refresh_ms: float | None = None

    def load(self) -> None:
        timeline = json.loads((self.folder / "timeline.json").read_text())
        self.gap_times = [t for t, _ in timeline["gaps"]]
        self.gaps = [gap for _, gap in timeline["gaps"]]
        self.usage_times = [u["t"] for u in timeline["usage"]]
        self.cpu = [u["cpu"] for u in timeline["usage"]]
        render = [u.get("render_cpu") for u in timeline["usage"]]
        if render and all(value is not None for value in render):
            # The render server draws the app's layers outside its process, so count it too.
            self.cpu = [app + server for app, server in zip(self.cpu, render)]
            self.cpu_label = "CPU, app + render server"
        self.memory = [u["footprint_mb"] for u in timeline["usage"]]
        self.launch = timeline["launch"]
        self.window = tuple(timeline["window"])  # type: ignore[assignment]
        self.refresh_ms = timeline.get("refresh_ms")

    def value_at(self, series: list[float], when: float) -> float | None:
        if not self.usage_times or not self.usage_times[0] <= when <= self.usage_times[-1]:
            return None
        index = bisect.bisect_right(self.usage_times, when)
        if index == len(self.usage_times):
            return series[-1]
        t0, t1 = self.usage_times[index - 1], self.usage_times[index]
        v0, v1 = series[index - 1], series[index]
        return v0 + (v1 - v0) * (when - t0) / (t1 - t0) if t1 > t0 else v0

    def cpu_percent(self, when: float, span: float = 0.5) -> float | None:
        now, before = self.value_at(self.cpu, when), self.value_at(self.cpu, when - span)
        if now is None or before is None:
            return None
        return 100 * (now - before) / span

    def reading_time(self, when: float) -> tuple[float, bool]:
        """When to read usage at `when`: then, or at the last sample once the recording has ended."""
        if self.usage_times and when > self.usage_times[-1]:
            return self.usage_times[-1], True
        return when, False

    def recent_gaps(self, when: float, span: float) -> list[tuple[float, float]]:
        lo = bisect.bisect_left(self.gap_times, when - span)
        hi = bisect.bisect_right(self.gap_times, when)
        return list(zip(self.gap_times[lo:hi], self.gaps[lo:hi]))

    def last_frame(self, when: float) -> float | None:
        """The time of the last frame at or before `when`, if there was one."""
        index = bisect.bisect_right(self.gap_times, when)
        return self.gap_times[index - 1] if index else None

    def hitches_between(self, start: float, end: float, refresh: float) -> int:
        lo = bisect.bisect_left(self.gap_times, start)
        hi = bisect.bisect_right(self.gap_times, end)
        return sum(1 for gap in self.gaps[lo:hi] if gap > 1.5 * refresh)


def frames(video: Path, start: float, duration: float, size: tuple[int, int]) -> subprocess.Popen[bytes]:
    """Decodes a recording at a constant 60 fps from `start`, keeping each frame on screen until the next."""
    return subprocess.Popen(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-i", str(video),
            "-vf", (
                f"fps={FPS}:start_time=0,trim=start={start:.4f}:duration={duration:.4f},setpts=PTS-STARTPTS,"
                f"scale={size[0]}:{size[1]}:flags=lanczos,format=rgb24"
            ),
            "-f", "rawvideo", "-",
        ],
        stdout=subprocess.PIPE,
    )


def screen_mask(size: tuple[int, int]) -> Image.Image:
    mask = Image.new("L", size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=round(size[0] * 0.13), fill=255)
    return mask


class Renderer:
    def __init__(self, args: argparse.Namespace, left: Side, right: Side, screen: tuple[int, int], refresh_ms: float) -> None:
        self.args = args
        self.sides = (left, right)
        self.screen = screen
        self.mask = screen_mask(screen)
        self.refresh = refresh_ms / 1000
        center = WIDTH // 2
        self.screen_x = (center - GAP // 2 - screen[0], center + GAP // 2)
        self.panel_x = (self.screen_x[0] - 48 - PANEL_W, self.screen_x[1] + screen[0] + 48)
        self.title_font = font(40, bold=True)
        self.name_font = font(34, bold=True)
        self.detail_font = font(21)
        self.label_font = font(20)
        self.big_font = font(84, mono=True, bold=True)
        self.mid_font = font(44, mono=True, bold=True)
        self.small_font = font(18, mono=True)
        self.base = self._background()

    def _background(self) -> Image.Image:
        image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
        draw = ImageDraw.Draw(image)
        draw.text((WIDTH // 2, 54), self.args.title, font=self.title_font, fill=TEXT, anchor="mm")
        if self.args.footer:
            draw.text((WIDTH // 2, HEIGHT - 34), self.args.footer, font=self.detail_font, fill=MUTED, anchor="mm")
        for side, x in zip(self.sides, self.panel_x):
            draw.text((x, SCREEN_TOP + 4), side.name, font=self.name_font, fill=side.accent)
            draw.text((x, SCREEN_TOP + 50), side.detail, font=self.detail_font, fill=MUTED)
        return image

    def chart(self, draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], side: Side, now: float) -> None:
        left, top, right, bottom = box
        span = 3.0
        ceiling = 4 * self.refresh
        draw.rectangle(box, outline=GRID)
        for multiple, label in ((1, f"{1000 * self.refresh:.0f} ms"), (2, f"{2000 * self.refresh:.0f} ms")):
            y = bottom - (bottom - top) * multiple * self.refresh / ceiling
            draw.line((left, y, right, y), fill=GRID)
            draw.text((right + 8, y), label, font=self.small_font, fill=MUTED, anchor="lm")
        for when, gap in side.recent_gaps(now, span):
            x = right - (right - left) * (now - when) / span
            height = (bottom - top) * min(gap, ceiling) / ceiling
            hitch = gap > 1.5 * self.refresh
            draw.line((x, bottom, x, bottom - height), fill=HITCH if hitch else side.accent, width=3 if hitch else 2)

    def sparkline(self, draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], points: list[float | None], ceiling: float, accent: tuple[int, int, int]) -> None:
        left, top, right, bottom = box
        draw.rectangle(box, outline=GRID)
        line = []
        for index, value in enumerate(points):
            if value is None:
                continue
            x = left + (right - left) * index / max(len(points) - 1, 1)
            y = bottom - (bottom - top) * min(value, ceiling) / ceiling
            line.append((x, y))
        if len(line) > 1:
            draw.line(line, fill=accent, width=3)

    def panel(self, draw: ImageDraw.ImageDraw, side: Side, x: int, now: float, elapsed: float) -> None:
        y = SCREEN_TOP + 110
        if self.args.launch and side.launch:
            started = side.launch["launch_started"]
            settled = side.launch["content_settled"]
            done = now >= settled
            shown = min(now, settled) - started
            draw.text((x, y), "launch to content", font=self.label_font, fill=MUTED)
            draw.text((x, y + 26), f"{max(shown, 0):.2f} s", font=self.big_font, fill=side.accent if done else TEXT)
            y += 150
        recent = side.recent_gaps(now, 0.5)
        moving = bool(recent) and now - recent[-1][0] < IDLE_AFTER
        if not moving:
            # Between motions, hold the last motion's rate in grey rather than blanking it, which
            # read as a missing number on the side that settles sooner.
            last = side.last_frame(now)
            recent = [] if last is None else [(t, gap) for t, gap in side.recent_gaps(last, 0.5) if t >= side.start]
        # A frame stays on screen a whole number of refresh intervals, so each gap counts as the
        # nearest whole number of them; the recorder's timestamp jitter would otherwise read above
        # the display's own rate.
        shown = sum(max(1, round(gap / self.refresh)) for _, gap in recent)
        fps = len(recent) / (shown * self.refresh) if recent else None
        draw.text((x, y), "fps while moving", font=self.label_font, fill=MUTED)
        draw.text((x, y + 26), f"{fps:5.1f}" if fps else "   –", font=self.big_font, fill=TEXT if moving else MUTED)
        y += 130
        draw.text((x, y), "frame times, last 3 s", font=self.label_font, fill=MUTED)
        self.chart(draw, (x, y + 28, x + PANEL_W - 64, y + 168), side, now)
        hitches = side.hitches_between(side.start, now, self.refresh)
        draw.text((x, y + 182), "hitches so far", font=self.label_font, fill=MUTED)
        draw.text((x, y + 206), f"{hitches:5d}", font=self.mid_font, fill=HITCH if hitches else TEXT)
        y += 272
        reading, held = side.reading_time(now)
        cpu = side.cpu_percent(reading)
        draw.text((x, y), side.cpu_label, font=self.label_font, fill=MUTED)
        draw.text((x, y + 24), f"{cpu:5.0f}%" if cpu is not None else "   –", font=self.mid_font, fill=TEXT)
        history = [side.cpu_percent(now - 6 + i * 0.1) for i in range(61)]
        # Start the sparkline below its label, which runs past x + 200 when it names the render server.
        self.sparkline(draw, (x + 200, y + 32, x + PANEL_W, y + 88), history, self.args.cpu_ceiling, side.accent)
        y += 104
        memory = side.value_at(side.memory, reading)
        draw.text((x, y), "memory footprint", font=self.label_font, fill=MUTED)
        draw.text((x, y + 24), f"{memory:5.0f} MB" if memory is not None else "   –", font=self.mid_font, fill=TEXT)
        if held:
            draw.text((x, y + 84), "recording ended; last readings held", font=self.small_font, fill=MUTED)

    def compose(self, screens: tuple[bytes, bytes], elapsed: float) -> bytes:
        image = self.base.copy()
        draw = ImageDraw.Draw(image)
        for side, pixels, sx, px in zip(self.sides, screens, self.screen_x, self.panel_x):
            image.paste(Image.frombytes("RGB", self.screen, pixels), (sx, SCREEN_TOP), self.mask)
            self.panel(draw, side, px, side.start + elapsed, elapsed)
        return image.tobytes()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("-o", "--output", type=Path, required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--footer", default="")
    parser.add_argument("--left-name", required=True)
    parser.add_argument("--left-detail", default="")
    parser.add_argument("--left-accent", default="#64D2FF")
    parser.add_argument("--right-name", required=True)
    parser.add_argument("--right-detail", default="")
    parser.add_argument("--right-accent", default="#FFD60A")
    parser.add_argument("--launch", action="store_true", help="start each side at its launch, not the scenario")
    parser.add_argument("--lead", type=float, default=0.5, help="seconds shown before the start, at most what both recordings have")
    parser.add_argument("--duration", type=float, help="seconds to render; the longer scenario window if unset")
    parser.add_argument("--refresh-ms", type=float, help="the refresh interval hitches are judged by; the analyzer's if unset")
    parser.add_argument("--cpu-ceiling", type=float, default=100)
    args = parser.parse_args()

    sides = (
        Side(args.left, args.left_name, args.left_detail, color(args.left_accent)),
        Side(args.right, args.right_name, args.right_detail, color(args.right_accent)),
    )
    for side in sides:
        if not (side.folder / "screen.mp4").is_file():
            raise SystemExit(f"{side.folder} has no screen.mp4.")
        if not (side.folder / "timeline.json").is_file():
            raise SystemExit(f"{side.folder} has no timeline.json: run analyze.py, which writes one only for a measured run.")
        side.load()
        if args.launch and not side.launch:
            raise SystemExit(f"{side.folder} has no measured launch.")

    # Each side starts the same lead before its own moment, so the two stay aligned. The lead
    # shrinks to what the shorter recording has before that moment.
    anchors = [side.launch["launch_started"] if args.launch else side.window[0] for side in sides]  # type: ignore[index]
    lead = max(min(args.lead, *anchors), 0.0)
    if lead < args.lead:
        print(f"Lead shortened to {lead:.2f} s: a recording starts {lead:.2f} s before its moment.")
    for side, anchor in zip(sides, anchors):
        side.start = anchor - lead

    if args.refresh_ms is not None:
        refresh_ms = args.refresh_ms
    else:
        measured = {side.refresh_ms for side in sides}
        if None in measured or len(measured) != 1:
            raise SystemExit("The two runs weren't analyzed with one refresh interval; pass --refresh-ms.")
        refresh_ms = measured.pop()  # type: ignore[assignment]
    if args.duration:
        duration = args.duration
    elif args.launch:
        duration = max(s.launch["content_settled"] - s.launch["launch_started"] for s in sides if s.launch) + lead + 1.5
    else:
        duration = max(s.window[1] - s.window[0] for s in sides) + 2 * lead

    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height", "-of", "csv=p=0", str(args.left / "screen.mp4")],
        capture_output=True, text=True, check=True,
    ).stdout.strip().split(",")
    screen = (round(SCREEN_H * int(probe[0]) / int(probe[1]) / 2) * 2, SCREEN_H)
    renderer = Renderer(args, *sides, screen, refresh_ms)
    render(renderer, sides, screen, duration, args.output)
    print(args.output)


def render(renderer: Renderer, sides: tuple[Side, Side], screen: tuple[int, int], duration: float, output: Path) -> None:
    """Decodes both recordings, composes each frame and encodes the clip, stopping on any ffmpeg failure."""
    frame_bytes = screen[0] * screen[1] * 3
    decoders = [frames(side.folder / "screen.mp4", side.start, duration, screen) for side in sides]
    encoder = subprocess.Popen(
        [
            "ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{WIDTH}x{HEIGHT}",
            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "16", "-pix_fmt", "yuv420p",
            "-profile:v", "high", "-movflags", "+faststart", str(output),
        ],
        stdin=subprocess.PIPE,
    )
    assert encoder.stdin is not None
    last: list[bytes] = [bytes(frame_bytes), bytes(frame_bytes)]
    decoded = [0, 0]
    ended = [False, False]
    try:
        for index in range(round(duration * FPS)):
            for i, decoder in enumerate(decoders):
                if ended[i]:
                    continue
                assert decoder.stdout is not None
                chunk = decoder.stdout.read(frame_bytes)
                if len(chunk) == frame_bytes:
                    last[i] = chunk
                    decoded[i] += 1
                    continue
                # A recording that ends before the clip does holds its last frame, but only
                # after a clean end of the stream with at least one frame decoded.
                ended[i] = True
                if decoder.wait() != 0 or decoded[i] == 0:
                    raise SystemExit(f"Couldn't decode {sides[i].folder / 'screen.mp4'}.")
            encoder.stdin.write(renderer.compose((last[0], last[1]), index / FPS))
        # A decoder that delivered every frame the clip needed stops at the clip's length by
        # itself. What it has left is drained, and it has to exit cleanly too.
        for i, decoder in enumerate(decoders):
            if ended[i]:
                continue
            assert decoder.stdout is not None
            decoder.stdout.read()
            if decoder.wait(timeout=60) != 0:
                raise SystemExit(f"Couldn't decode {sides[i].folder / 'screen.mp4'}.")
        encoder.stdin.close()
        if encoder.wait() != 0:
            raise SystemExit(f"Couldn't encode {output}.")
    finally:
        # Only a render that already failed gets here with a decoder still running; it's
        # stopped without reading its status, since the failure is already reported.
        for decoder in decoders:
            if decoder.poll() is None:
                decoder.kill()
            decoder.wait()
        if encoder.poll() is None:
            encoder.kill()
            encoder.wait()


if __name__ == "__main__":
    main()
