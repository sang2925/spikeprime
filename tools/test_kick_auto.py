"""Run: cd tools && python3 test_kick_auto.py"""
import asyncio, contextlib, io, unittest
from kick_auto import run, backward, wrap_step, stop_planned, end_state, wheel_summary, csv_rows, parse_args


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


class Modes(unittest.TestCase):
    def test_default_mode_is_clean_and_never_stops_on_purpose(self):
        a = parse_args([])
        self.assertEqual((a.runs, a.slot, a.mode, a.tag), (20, 19, "clean", ""))
        self.assertFalse(any(stop_planned("clean", n) for n in range(1, 21)))

    def test_alternating_is_optional_and_stops_even_runs(self):
        a = parse_args(["10", "19", "--mode", "alternating"])
        self.assertEqual(a.mode, "alternating")
        self.assertEqual([stop_planned("alternating", n) for n in range(1, 5)], [False, True, False, True])

    def test_tags(self):
        self.assertEqual(parse_args(["--tag", "floor"]).tag, "floor")
        self.assertEqual(parse_args(["--after-power-on"]).tag, "after-power-on")
        self.assertEqual(parse_args(["--after-power-on", "--tag", "x"]).tag, "x")

    def test_old_positional_runs_and_slot_still_work(self):
        a = parse_args(["5", "19"])
        self.assertEqual((a.runs, a.slot), (5, 19))

    def test_only_slot_19_allowed_before_bluetooth(self):
        for slot in [*range(-1, 19), 20]:
            with self.subTest(slot=slot):
                with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                    parse_args(["5", str(slot)])
                with self.assertRaisesRegex(ValueError, "slot 19"):
                    asyncio.run(run(5, slot))


class EndState(unittest.TestCase):
    def test_labels(self):
        self.assertEqual(end_state(False, True), "finished")
        self.assertEqual(end_state(True, True), "finished")      # ended by itself before the planned stop
        self.assertEqual(end_state(True, False), "stopped")
        self.assertEqual(end_state(False, False), "timeout_stopped")   # 15 s timeout, then stopped by command


class WheelSummary(unittest.TestCase):
    def test_wheels_counted_separately(self):
        results = [(-20, 0), (0, 18), (-12, 9), (0, 0), None, (-3, 2)]
        ws = wheel_summary(results)
        self.assertEqual(ws["runs"], 5)
        self.assertEqual((ws["A_kicks"], ws["A_worst"]), (2, -20))
        self.assertEqual((ws["B_kicks"], ws["B_worst"]), (2, 18))
        self.assertEqual((ws["both"], ws["either"], ws["A_only"], ws["B_only"]), (1, 3, 1, 1))

    def test_no_data(self):
        ws = wheel_summary([None])
        self.assertEqual((ws["runs"], ws["either"], ws["A_worst"], ws["B_worst"]), (0, 0, 0, 0))


class CsvOrder(unittest.TestCase):
    def test_rows_are_in_time_order_with_start_marker_first(self):
        samples = [(0.5, 0, 0, 0, 0), (1.0, 1, -1, 0, 0), (1.5, 2, -2, 0, 0), (5.0, 3, -3, 0, 0), (5.2, 4, -4, 0, 0)]
        starts = [(1, 1.0, "finished", 100), (2, 5.0, "finished", 99)]
        rows = csv_rows(samples, starts, "floor")
        times = [float(r[0]) for r in rows]
        self.assertEqual(times, sorted(times))
        markers = [(i, r[5]) for i, r in enumerate(rows) if r[5] != ""]
        self.assertEqual([m[1] for m in markers], [1, 2])
        self.assertEqual(rows[markers[0][0] + 1][0], "1.000")   # sample at the same time follows the marker
        self.assertEqual(rows[markers[0][0]][6:], [100, "floor"])


if __name__ == "__main__":
    unittest.main()
