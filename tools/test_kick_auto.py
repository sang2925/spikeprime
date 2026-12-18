"""Run: cd tools && python3 test_kick_auto.py"""
import unittest
from kick_auto import backward, wrap_step


class WrapStep(unittest.TestCase):
    def test_crossing_the_180_line_is_a_small_step(self):
        self.assertEqual(wrap_step(179, -179), 2)
        self.assertEqual(wrap_step(-179, 179), -2)
        self.assertEqual(wrap_step(10, 40), 30)


class Backward(unittest.TestCase):
    def test_kick_before_forward_move_is_found(self):
        # (t, A deg, B deg, A power, B power): A dips 20 back, B rises 18 back, then both drive forward
        samples = [(0.9, 100, -100, 0, 0), (1.05, 80, -82, -3000, 3000), (1.1, 100, -100, 0, 0), (1.5, 400, -400, 5000, -5000)]
        self.assertEqual(backward(samples, 1.0), (-20, 18))

    def test_forward_only_start_is_zero(self):
        samples = [(0.9, 0, 0, 0, 0), (1.1, 30, -30, 5000, -5000)]
        self.assertEqual(backward(samples, 1.0), (0, 0))

    def test_no_reading_before_start_gives_none(self):
        self.assertIsNone(backward([(1.1, 0, 0, 0, 0)], 1.0))


if __name__ == "__main__":
    unittest.main()
