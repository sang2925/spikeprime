"""Run: python3 tools/test_video_breakdown.py"""
import random, unittest
from video_breakdown import find_spikes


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


if __name__ == "__main__":
    unittest.main()
