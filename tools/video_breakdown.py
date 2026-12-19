"""Break a robot video into timestamped image grids, to spot wheel jerks frame by frame.
Usage: python3 tools/video_breakdown.py <video> [seconds ...] [--crop lower|full] [--fps 10] [--detect audio|motion|both]
No seconds given: finds sudden loud sounds (start chime, clunks) AND sudden visual motion spikes (short
jumps in the picture, e.g. a wheel jerk while the robot is parked), and uses those times. Motion detection
also works on silent clips. Each printed time says where it came from: audio, motion, audio+motion, or manual.
--detect audio or --detect motion limits auto-detection to one source.
Writes <video name>_frames/ next to the video: overview.png (one frame per second, full frame)
and event_<sec>s.png (1.5 s around each time). Needs ffmpeg and ffprobe; standard library only.
Timestamps are drawn by this script, so ffmpeg builds without drawtext work too."""
import argparse, array, math, statistics, struct, subprocess, sys, zlib
from pathlib import Path

WINDOW_BEFORE, WINDOW_AFTER = 0.7, 0.8  # seconds kept before and after each event time
EVENT_COLS, OVERVIEW_COLS = 5, 6
EVENT_WIDTH, OVERVIEW_WIDTH = 480, 320  # pixels per tile
LOWER_CROP = 0.55  # --crop lower keeps the bottom 55% of the frame, where the rear wheels usually are
AUDIO_RATE, AUDIO_STEP = 8000, 0.05  # Hz, seconds per loudness reading
RECENT = 4  # loudness readings that make up "the level just before" (0.2 s)
SPIKE_GAP, MAX_SPIKES = 1.0, 8  # seconds between reported audio spikes, audio spikes kept
MOTION_FPS, MOTION_WIDTH = 10, 160   # frames per second and width of the small grey frames used for motion
MOTION_MERGE_S = 0.3     # motion spikes closer than this are one event
COMBINE_S = 0.5          # keep paired motion inside the audio event grid
MAX_EVENTS = 12          # events kept when times are auto-detected
LABEL_SCALE = 2
YELLOW, BLACK = b"\xff\xe0\x00", b"\x00\x00\x00"
FONT = {  # 5x7 pixel digits, one number per row, high bit = left pixel
    "0": (14, 17, 19, 21, 25, 17, 14), "1": (4, 12, 4, 4, 4, 4, 14), "2": (14, 17, 1, 2, 4, 8, 31),
    "3": (30, 1, 1, 14, 1, 1, 30), "4": (2, 6, 10, 18, 31, 2, 2), "5": (31, 16, 30, 1, 1, 17, 14),
    "6": (6, 8, 16, 30, 17, 17, 14), "7": (31, 1, 2, 4, 8, 8, 8), "8": (14, 17, 17, 14, 17, 17, 14),
    "9": (14, 17, 17, 15, 1, 2, 12), ":": (0, 12, 12, 0, 12, 12, 0), ".": (0, 0, 0, 0, 0, 12, 12),
}


def run(cmd):
    result = subprocess.run(cmd, capture_output=True)
    if result.returncode:
        sys.exit(f"{cmd[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def clock(t):
    t = round(t, 2)
    return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def parse_ppm(data):
    """Split ffmpeg's PPM stream ("P6\\n<w> <h>\\n255\\n" + pixels, repeated) into (w, h, rgb) frames."""
    frames, i = [], 0
    while i < len(data):
        header_end = i
        for _ in range(3):
            header_end = data.index(b"\n", header_end) + 1
        w, h = map(int, data[i:header_end].split(b"\n")[1].split())
        frames.append((w, h, bytearray(data[header_end:header_end + w * h * 3])))
        i = header_end + w * h * 3
    return frames


def draw_label(w, pix, text):
    s = LABEL_SCALE
    box_w, box_h = (len(text) * 6 + 2) * s, 9 * s
    for y in range(box_h):
        pix[y * w * 3:(y * w + box_w) * 3] = BLACK * box_w
    for n, ch in enumerate(text):
        for row, bits in enumerate(FONT[ch]):
            for col in range(5):
                if bits >> (4 - col) & 1:
                    x = (1 + n * 6 + col) * s
                    for dy in range(s):
                        o = (((1 + row) * s + dy) * w + x) * 3
                        pix[o:o + 3 * s] = YELLOW * s


def write_png(path, w, h, rgb):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\x00" + rgb[y * w * 3:(y + 1) * w * 3] for y in range(h))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def grid(path, video, start, duration, fps, crop, width, cols):
    frames = parse_ppm(run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-t", f"{duration:.3f}", "-i", str(video),
                            "-vf", f"fps={fps},{crop}scale={width}:-2", "-pix_fmt", "rgb24",  # 8-bit even for HDR
                            "-f", "image2pipe", "-c:v", "ppm", "-"]))
    if not frames:
        sys.exit(f"no frames between {start:.2f} s and {start + duration:.2f} s")
    w, h = frames[0][0], frames[0][1]
    sheet_w, rows = cols * w, math.ceil(len(frames) / cols)
    sheet = bytearray(sheet_w * rows * h * 3)
    for k, (_, _, pix) in enumerate(frames):
        draw_label(w, pix, clock(start + k / fps))
        r, c = divmod(k, cols)
        for y in range(h):
            o = ((r * h + y) * sheet_w + c * w) * 3
            sheet[o:o + w * 3] = pix[y * w * 3:(y + 1) * w * 3]
    write_png(path, sheet_w, rows * h, sheet)
    return path


def loudness(video):
    """RMS loudness every AUDIO_STEP seconds; empty if the video has no sound."""
    result = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", str(AUDIO_RATE),
                             "-f", "s16le", "-"], capture_output=True)
    if result.returncode:
        return []
    samples = array.array("h", result.stdout[:len(result.stdout) // 2 * 2])
    if sys.byteorder == "big":
        samples.byteswap()
    n = int(AUDIO_RATE * AUDIO_STEP)
    return [math.sqrt(sum(x * x for x in samples[i:i + n]) / n) for i in range(0, len(samples) - n + 1, n)]


def find_spikes(rms, step=AUDIO_STEP):
    """Times (s) where loudness jumps far above the level just before: chimes and clunks."""
    if len(rms) <= RECENT:
        return []
    rise = [rms[i] - sum(rms[i - RECENT:i]) / RECENT for i in range(RECENT, len(rms))]
    mid = statistics.median(rise)
    spread = statistics.median(abs(r - mid) for r in rise)
    quiet = statistics.median(rms)
    candidates = sorted(((r, i + RECENT) for i, r in enumerate(rise)
                         if r > mid + 6 * spread and rms[i + RECENT] > 2 * quiet), reverse=True)
    kept = []
    for _, i in candidates:
        if len(kept) < MAX_SPIKES and all(abs(i - j) * step >= SPIKE_GAP for j in kept):
            kept.append(i)
    return sorted(round(i * step, 2) for i in kept)


def frame_diffs(video, fps=MOTION_FPS, width=MOTION_WIDTH):
    """Mean absolute change (0-255) between consecutive small grey frames, one value per 1/fps s."""
    data = run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={width}:-2,format=gray",
                "-f", "rawvideo", "-pix_fmt", "gray", "-"])
    probe = run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={fps},scale={width}:-2,format=gray",
                 "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"])
    size = len(probe)
    if size == 0:
        return []
    frames = [data[i:i + size] for i in range(0, len(data) - size + 1, size)]
    return [sum(abs(a - b) for a, b in zip(frames[k - 1], frames[k])) / size for k in range(1, len(frames))]


def find_motion_spikes(diffs, fps=MOTION_FPS):
    """Times (s) of short, sudden jumps in the picture.
    Steady driving or a steady camera pan gives a high change on many frames in a row, so each frame's change is
    compared with the typical change in the 1 s around it. A jerk is a short burst that stands out from that."""
    n = len(diffs)
    if n < 3:
        return []
    half = max(2, int(round(fps * 0.5)))
    score = []
    for i in range(n):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        around = sorted(diffs[lo:i] + diffs[i + 1:hi])
        base = statistics.median(around) if around else 0
        score.append(diffs[i] - base)
    mid = statistics.median(score)
    spread = statistics.median(abs(x - mid) for x in score)
    typical = statistics.median(diffs)
    floor = max(0.8, 0.25 * typical)   # ignore tiny changes from compression noise
    cand = [i for i in range(n) if score[i] > mid + 6 * spread and score[i] > floor]
    events = []   # [peak index, peak score]
    for i in cand:
        if events and (i - events[-1][0]) / fps < MOTION_MERGE_S:
            if score[i] > events[-1][1]:
                events[-1] = [i, score[i]]
        else:
            events.append([i, score[i]])
    events.sort(key=lambda e: e[1], reverse=True)
    # diffs[k] compares frame k with frame k+1, whose time is (k+1)/fps
    return sorted(round((i + 1) / fps, 2) for i, _ in events[:MAX_EVENTS])


def combine_events(audio, motion, gap=COMBINE_S):
    """Pair nearby audio and motion peaks once each, closest pairs first."""
    pairs = sorted((abs(a - m), i, j) for i, a in enumerate(audio)
                   for j, m in enumerate(motion) if abs(a - m) <= gap)
    used_audio, used_motion = set(), set()
    for _, i, j in pairs:
        if i not in used_audio and j not in used_motion:
            used_audio.add(i)
            used_motion.add(j)
    out = [(t, "audio+motion" if i in used_audio else "audio") for i, t in enumerate(audio)]
    out.extend((t, "motion") for j, t in enumerate(motion) if j not in used_motion)
    return sorted(out)[:MAX_EVENTS]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("video", type=Path)
    parser.add_argument("seconds", nargs="*", type=float, help="event times; default: audio spikes")
    parser.add_argument("--crop", choices=["lower", "full"], default="lower", help="event grids only")
    parser.add_argument("--fps", type=float, default=10, help="event grid frames per second")
    parser.add_argument("--detect", choices=["audio", "motion", "both"], default="both",
                        help="auto-detect events from sound, picture motion, or both (default)")
    args = parser.parse_args()
    duration = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(args.video)]))
    bad = [t for t in args.seconds if not 0 <= t <= duration]
    if bad:
        parser.error(f"times outside the video (0-{duration:.1f} s): {bad}")
    out = args.video.parent / f"{args.video.stem}_frames"
    out.mkdir(exist_ok=True)
    if args.seconds:
        events = [(t, "manual") for t in args.seconds]
        print("events (s, source):", ", ".join(f"{t:.2f} {src}" for t, src in events))
    else:
        audio = find_spikes(loudness(args.video)) if args.detect in ("audio", "both") else []
        motion = find_motion_spikes(frame_diffs(args.video)) if args.detect in ("motion", "both") else []
        events = combine_events(audio, motion)
        print("events (s, source):", ", ".join(f"{t:.2f} {src}" for t, src in events) or "none found")
    times = [t for t, _ in events]
    crop = f"crop=iw:ih*{LOWER_CROP}:0:ih*{1 - LOWER_CROP:.2f}," if args.crop == "lower" else ""
    made = [grid(out / "overview.png", args.video, 0, duration, 1, "", OVERVIEW_WIDTH, OVERVIEW_COLS)]
    for t in times:
        start = max(0.0, t - WINDOW_BEFORE)
        made.append(grid(out / f"event_{t:g}s.png", args.video, start, t + WINDOW_AFTER - start,
                         args.fps, crop, EVENT_WIDTH, EVENT_COLS))
    print("\n".join(str(p) for p in made))


if __name__ == "__main__":
    main()
