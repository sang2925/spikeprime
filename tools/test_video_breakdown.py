"""Run: cd tools && python3 test_video_breakdown.py
Clip tests make small videos with ffmpeg in a temporary folder (skipped if ffmpeg is missing)."""
import contextlib, io, os, random, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from video_breakdown import find_spikes, find_motion_spikes, combine_events, frame_diffs, loudness, main

HAVE_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None


class FindSpikes(unittest.TestCase):
    def test_finds_clunk_and_chime_once_each_and_ignores_background(self):
        rng = random.Random(1)
        rms = [100 + rng.uniform(-10, 10) for _ in range(400)]  # 20 s of room noise
        rms[100] = rms[101] = 3000      # clunk at 5.0 s
        rms[110] = 2500                 # echo 0.5 s later: same event
        for i in range(300, 320):       # chime at 15.0 s, held for 1 s
            rms[i] = 2000
        self.assertEqual(find_spikes(rms), [5.0, 15.0])

    def test_silent_or_short_audio_gives_nothing(self):
        self.assertEqual(find_spikes([]), [])
        self.assertEqual(find_spikes([100.0] * 3), [])


class MotionSpikes(unittest.TestCase):
    def test_short_burst_found_steady_motion_ignored(self):
        rng = random.Random(2)
        diffs = [0.2 + rng.uniform(0, 0.1) for _ in range(200)]   # 20 s at 10 fps, still scene
        for i in range(40, 80):
            diffs[i] = 1.5 + rng.uniform(0, 0.2)                   # steady driving 4-8 s
        diffs[140] = diffs[142] = 6.0                              # jerk at 14 s and return
        found = find_motion_spikes(diffs)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0], 14.3, delta=0.25)

    def test_flat_or_short_gives_nothing(self):
        self.assertEqual(find_motion_spikes([]), [])
        self.assertEqual(find_motion_spikes([0.5] * 50), [])


class Combine(unittest.TestCase):
    def test_distinct_clunks_keep_their_own_grids(self):
        times = [15, 16.2, 17.4]
        self.assertEqual(combine_events(times, []), [(t, "audio") for t in times])

    def test_motion_outside_audio_grid_is_kept(self):
        self.assertEqual(combine_events([15], [16.1]), [(15, "audio"), (16.1, "motion")])

    def test_only_closest_motion_is_paired(self):
        self.assertEqual(combine_events([15], [14.6, 15.1]), [(14.6, "motion"), (15, "audio+motion")])

    def test_nearby_audio_and_motion_become_one_event(self):
        self.assertEqual(combine_events([2.0, 19.0], [2.4, 14.0]),
                         [(2.0, "audio+motion"), (14.0, "motion"), (19.0, "audio")])


def make_clip(path, seconds, box_x, audio=None):
    """Grey background with a black box whose x position is the ffmpeg expression box_x."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"color=c=gray:size=640x360:rate=30:duration={seconds}",
           "-f", "lavfi", "-i", f"color=c=black:size=60x60:rate=30:duration={seconds}"]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"anoisesrc=color=pink:amplitude=0.02:duration={seconds}:sample_rate=44100"]
    cmd += ["-filter_complex", f"[0][1]overlay=x='{box_x}':y=200,noise=alls=4:allf=t[v]"
            + (f";[2:a]volume=enable='{audio}':volume=30[a]" if audio else ""), "-map", "[v]"]
    if audio:
        cmd += ["-map", "[a]", "-c:a", "aac", "-shortest"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", str(path)]
    subprocess.run(cmd, check=True, capture_output=True)


def run_main(args):
    old = sys.argv
    sys.argv = ["video_breakdown.py"] + [str(a) for a in args]
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            main()
    finally:
        sys.argv = old
    return out.getvalue()


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg/ffprobe not installed")
class ClipTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        d = Path(cls.tmp.name)
        cls.silent = d / "silent_jerk.mp4"
        # completely silent clip (no audio stream): box jumps at 5 s and 12 s and jumps back 0.2 s later
        make_clip(cls.silent, 20, "100+if(between(t,5,5.2),40,0)+if(between(t,12,12.2),-30,0)")
        cls.audio = d / "drive_jerk_audio.mp4"
        # sound at 2 s and 19 s; box drives steadily 4-8 s; box jerks at 14 s while parked
        make_clip(cls.audio, 24, "60+if(between(t,4,8),60*(t-4),if(gte(t,8),240,0))+if(between(t,14,14.2),35,0)",
                  audio="between(t,2,2.5)+between(t,19,19.1)")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_silent_clip_visual_jerks_are_found(self):
        self.assertEqual(loudness(self.silent), [])
        found = find_motion_spikes(frame_diffs(self.silent))
        self.assertEqual(len(found), 2, found)
        self.assertAlmostEqual(found[0], 5.0, delta=0.3)
        self.assertAlmostEqual(found[1], 12.0, delta=0.3)
        out = run_main([self.silent])
        self.assertIn("motion", out)
        self.assertTrue((self.silent.parent / "silent_jerk_frames" / "overview.png").exists())
        self.assertTrue((self.silent.parent / "silent_jerk_frames" / "event_5.2s.png").exists())
        self.assertTrue((self.silent.parent / "silent_jerk_frames" / "event_12.2s.png").exists())

    def test_audio_clip_finds_sounds_and_silent_jerk_but_not_steady_driving(self):
        audio = find_spikes(loudness(self.audio))
        self.assertEqual(len(audio), 2, audio)
        out = run_main([self.audio])
        line = next(l for l in out.splitlines() if l.startswith("events"))
        self.assertIn("audio", line)
        self.assertIn("motion", line)
        events = [e.split() for e in line.split(":", 1)[1].split(",")]
        motion = [float(t) for t, src in events if "motion" in src]
        self.assertEqual(len(motion), 1, line)
        self.assertAlmostEqual(motion[0], 14.0, delta=0.3)
        self.assertFalse(any(4.0 <= float(t) <= 8.0 for t, _ in events), line)   # steady driving not an event

    def test_manual_times_are_labelled_manual(self):
        out = run_main([self.silent, 12])
        self.assertIn("12.00 manual", out)


if __name__ == "__main__":
    unittest.main()
