# Kick test, hub Python version of kick-test-leaf.llsp3 (2026-12-18, updated 2026-12-19).
# Upload to slot 19 ONLY (spike_run clears it first):
#   let it finish:   uv run --with bleak tools/spike_run.py 19 tools/kick_test_leaf.py
#   stop mid-move:   uv run --with bleak tools/spike_run.py 19 tools/kick_test_leaf.py 3.5
# Same steps as the Word Blocks test: pair B+A, then move forward 55 cm at 50%.
#
# PAUSE_MS = 0 (default): no waits, the same immediate order as the Word Blocks start
#   (pair, set speed, move). Set PAUSE_MS = STAGED_PAUSE_MS (1000) to wait 1 s before pairing and
#   before moving, like kick-test-leaf-staged.llsp3, so each step is 1 s apart.
# Note: spike_run.py starts this program from the PC over Bluetooth. That is still not exactly the same
#   as a Word Blocks program started with the hub button, so compare results with that in mind.
#
# Kick detection uses the motors' ABSOLUTE position (-180..179), unwrapped into a running angle, so a
# reset of the RELATIVE counter at program start or at motor_pair.pair() cannot look like a kick.
# If a relative position changes differently from the absolute angle (for example it jumps while the
# absolute angle stays flat), the log marks it "counter reset (not wheel motion)".
# Forward = A positive, B negative (AGENTS.md section 6), so backward = A negative and/or B positive.
# Wheels A and B are reported separately.
# Logs every 10 ms from program start until shortly after the move starts, then prints the log and the result.
import runloop, motor_pair, motor, time
from hub import port

STAGED_PAUSE_MS = 1000    # set PAUSE_MS = STAGED_PAUSE_MS for the staged version with 1 s waits
PAUSE_MS = 0              # default: no waits (same immediate order as Word Blocks)
SAMPLE_MS = 10
LOG_AFTER_MOVE_MS = 600   # keep logging this long after the move starts, then print (a start kick comes before this)
MOVE_CM, SPEED_PCT = 55, 50     # Leaf cutters' first move
CM_PER_ROTATION = 17.5          # what the Word Blocks move block assumes by default
DEG_PER_S_AT_100 = 1050         # large motor estimate, same as tools/test_turn.py
KICK_DEG = 5                    # backward wheel turn counted as a kick (about 0.3 cm)
RESET_REL_DEG = 3               # relative jump of at least this many degrees...

t0 = time.ticks_ms()
stage = "start"
move_started = None
done = False
# rows: (ms, stage, A rel, B rel, A angle, B angle, A deg/s, B deg/s, note)
#   rel = relative position as read; angle = unwrapped absolute position, degrees from program start
rows = []


def now():
    return time.ticks_diff(time.ticks_ms(), t0)


def wrap_step(last, new):
    """Change between two absolute readings (-180..179), taking the short way round."""
    return (new - last + 180) % 360 - 180


def read():
    return (motor.relative_position(port.A), motor.relative_position(port.B),
            motor.absolute_position(port.A), motor.absolute_position(port.B))


async def sample():
    global rows
    r0 = read()
    last_abs = [r0[2], r0[3]]
    angle = [0, 0]
    last_rel = [r0[0], r0[1]]
    last_key = None
    while not done:
        rel_a, rel_b, abs_a, abs_b = read()
        angle[0] += wrap_step(last_abs[0], abs_a)
        angle[1] += wrap_step(last_abs[1], abs_b)
        notes = []
        for name, rel, last, i in (("A", rel_a, last_rel[0], 0), ("B", rel_b, last_rel[1], 1)):
            d_rel = rel - last
            d_abs = angle[i] - prev_angle[i]
            if abs(d_rel - d_abs) >= RESET_REL_DEG:
                notes.append(name + " counter reset (not wheel motion)")
        prev_angle[0], prev_angle[1] = angle[0], angle[1]
        last_abs = [abs_a, abs_b]
        last_rel = [rel_a, rel_b]
        key = (stage, rel_a, rel_b, angle[0], angle[1], motor.velocity(port.A), motor.velocity(port.B))
        if key != last_key or notes:
            rows.append((now(),) + key + ("; ".join(notes),))
            last_key = key
        await runloop.sleep_ms(SAMPLE_MS)


prev_angle = [0, 0]


def wheel_result(index, backward_is_negative):
    """(worst backward degrees, time ms, stage) for one wheel, from unwrapped absolute angles."""
    col = 4 + index
    if backward_is_negative:
        worst = min(rows, key=lambda r: r[col])
        return min(0, worst[col]), worst[0], worst[1]
    worst = max(rows, key=lambda r: r[col])
    return max(0, worst[col]), worst[0], worst[1]


async def report():
    global done
    while move_started is None or now() < move_started + LOG_AFTER_MOVE_MS:
        await runloop.sleep_ms(SAMPLE_MS)
    done = True
    await runloop.sleep_ms(SAMPLE_MS * 2)
    print("t_ms stage A_rel B_rel A_deg B_deg A_deg/s B_deg/s note  (A_deg/B_deg = unwrapped absolute angle since start)")
    for r in rows:
        print(*r)
    resets = [r for r in rows if r[8]]
    for r in resets:
        print("counter reset at", r[0], "ms (", r[1], "):", r[8])
    a_back, a_t, a_stage = wheel_result(0, True)
    b_back, b_t, b_stage = wheel_result(1, False)
    a_kick = a_back <= -KICK_DEG
    b_kick = b_back >= KICK_DEG
    print("wheel A:", "KICK" if a_kick else "no kick", "- max backward", a_back, "deg at", a_t, "ms (" + a_stage + ")")
    print("wheel B:", "KICK" if b_kick else "no kick", "- max backward", b_back, "deg at", b_t, "ms (" + b_stage + ")")
    if a_kick or b_kick:
        which = "A and B" if a_kick and b_kick else "A only" if a_kick else "B only"
        print("KICK:", which)
    else:
        print("no kick")


async def main():
    global stage, move_started
    print("start: A rel", motor.relative_position(port.A), "abs", motor.absolute_position(port.A),
          "| B rel", motor.relative_position(port.B), "abs", motor.absolute_position(port.B),
          "| PAUSE_MS", PAUSE_MS)
    await runloop.sleep_ms(PAUSE_MS)
    stage = "pair"
    motor_pair.pair(motor_pair.PAIR_1, port.B, port.A)  # same as word block "set movement motors to BA"
    await runloop.sleep_ms(PAUSE_MS)
    stage = "move"
    move_started = now()
    await motor_pair.move_for_degrees(motor_pair.PAIR_1, int(MOVE_CM / CM_PER_ROTATION * 360), 0,
                                      velocity=int(SPEED_PCT / 100 * DEG_PER_S_AT_100))
    print("move finished at", now(), "ms")


runloop.run(sample(), report(), main())
