"""Run: cd tools && python3 test_kick_test_leaf.py
Runs tools/kick_test_leaf.py against fake hub modules (no hub, no Bluetooth) and checks what it prints."""
MOVE_START = [1e12]
import asyncio, contextlib, io, os, sys, time, types, unittest

HERE = os.path.dirname(os.path.abspath(__file__))


def run_script(rel_start, motion, reset_at_pair=True, pause_ms=None):
    """rel_start: (A, B) relative positions before start. motion(t_ms, stage) -> (A, B) physical wheel angle
    in degrees since start (A positive = forward, B negative = forward). Returns the printed text."""
    state = {"stage": "start", "paired": False}
    phys = {"A": 0.0, "B": 0.0}
    state_move_start = MOVE_START
    rel_offset = {"A": rel_start[0], "B": rel_start[1]}
    clock = {"t0": time.monotonic()}

    def elapsed_ms():
        return (time.monotonic() - clock["t0"]) * 1000

    def update():
        a, b = motion(elapsed_ms(), state["stage"])
        phys["A"], phys["B"] = a, b

    motor = types.ModuleType("motor")

    def absolute_position(p):
        update()
        v = int(round(phys[p])) % 360
        return v - 360 if v >= 180 else v

    def relative_position(p):
        update()
        return int(round(phys[p])) + rel_offset[p]

    motor.absolute_position = absolute_position
    motor.relative_position = relative_position
    motor.velocity = lambda p: 0

    motor_pair = types.ModuleType("motor_pair")
    motor_pair.PAIR_1 = 0

    def pair(*_):
        state["stage"] = "pair"
        if reset_at_pair:
            update()
            for p in ("A", "B"):
                rel_offset[p] = -int(round(phys[p]))   # relative counter zeroed at pairing
    motor_pair.pair = pair

    async def move_for_degrees(*_, **__):
        state["stage"] = "move"
        state_move_start[0] = elapsed_ms()
        await asyncio.sleep(0.7)
    motor_pair.move_for_degrees = move_for_degrees

    runloop = types.ModuleType("runloop")
    runloop.sleep_ms = lambda ms: asyncio.sleep(ms / 1000)

    def run(*coros):
        async def gather():
            await asyncio.gather(*coros)
        asyncio.run(gather())
    runloop.run = run

    hub = types.ModuleType("hub")
    hub.port = types.SimpleNamespace(A="A", B="B")

    saved = {k: sys.modules.get(k) for k in ("motor", "motor_pair", "runloop", "hub")}
    sys.modules.update(motor=motor, motor_pair=motor_pair, runloop=runloop, hub=hub)
    had = {k: hasattr(time, k) for k in ("ticks_ms", "ticks_diff")}
    time.ticks_ms = lambda: int(time.monotonic() * 1000)
    time.ticks_diff = lambda a, b: a - b
    try:
        with open(os.path.join(HERE, "kick_test_leaf.py")) as f:
            src = f.read()
        if pause_ms is not None:
            src = src.replace("\nPAUSE_MS = 0 ", f"\nPAUSE_MS = {pause_ms} ", 1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exec(compile(src, "kick_test_leaf.py", "exec"), {"__name__": "kick_test_leaf"})
        return out.getvalue()
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
        for k, h in had.items():
            if not h:
                delattr(time, k)


def still(t, stage):
    return 0, 0


def forward_after_move(t, stage):
    if stage != "move":
        return (0, 0)
    d = min(300, max(0, t - MOVE_START[0]))   # 1 deg/ms from the start of the move
    return (d, -d)


class KickTestLeaf(unittest.TestCase):
    def test_relative_reset_at_pair_is_not_a_kick(self):
        # A starts at 40, B at -35; pairing zeroes both relative counters; wheels never move before the move.
        # Staged (1 s pauses) so the reset is logged while the wheels are still.
        out = run_script((40, -35), forward_after_move, pause_ms="STAGED_PAUSE_MS")
        self.assertIn("PAUSE_MS 1000", out)
        self.assertIn("\nno kick\n", out)
        self.assertIn("wheel A: no kick", out)
        self.assertIn("wheel B: no kick", out)
        self.assertIn("counter reset (not wheel motion)", out)

    def test_relative_reset_with_default_no_pause_is_not_a_kick(self):
        # same reset, default PAUSE_MS = 0: the move starts right after pairing
        out = run_script((40, -35), forward_after_move)
        self.assertIn("PAUSE_MS 0", out)
        self.assertIn("\nno kick\n", out)
        self.assertIn("counter reset (not wheel motion)", out)

    def test_still_wheels_no_kick(self):
        out = run_script((0, 0), still, reset_at_pair=False)
        self.assertIn("\nno kick\n", out)

    def test_real_backward_kick_on_a_only(self):
        def motion(t, stage):
            if stage != "move":
                return 0, 0
            if t < MOVE_START[0] + 300:
                return -20, 0       # A turns backward 20 deg just after the move starts, B still
            d = min(300, max(0, t - MOVE_START[0] - 300))
            return d, -d
        out = run_script((40, -35), motion, pause_ms=1000)
        self.assertIn("wheel A: KICK", out)
        self.assertIn("wheel B: no kick", out)
        self.assertIn("KICK: A only", out)

    def test_real_backward_kick_on_b_only(self):
        def motion(t, stage):
            if stage == "pair":
                return 0, 25        # B backward is positive
            return forward_after_move(t, stage)
        out = run_script((0, 0), motion, reset_at_pair=False, pause_ms=1000)
        self.assertIn("wheel A: no kick", out)
        self.assertIn("wheel B: KICK", out)
        self.assertIn("KICK: B only", out)

    def test_kick_across_the_180_line(self):
        # wheels sit at abs 175; A kicks backward 20 deg across the +-180 wrap
        def motion(t, stage):
            base = 175
            if stage == "pair":
                return base - 20, -base
            a, b = forward_after_move(t, stage)
            return base + a, -base + b
        out = run_script((0, 0), motion, reset_at_pair=False, pause_ms=1000)
        self.assertIn("wheel A: KICK", out)

    def test_default_pause_is_zero_and_staged_is_available(self):
        with open(os.path.join(HERE, "kick_test_leaf.py")) as f:
            src = f.read()
        self.assertIn("\nPAUSE_MS = 0 ", src)
        self.assertIn("STAGED_PAUSE_MS = 1000", src)
        out = run_script((0, 0), still)
        self.assertIn("PAUSE_MS 0", out)


if __name__ == "__main__":
    unittest.main()
