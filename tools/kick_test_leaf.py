# Kick test, hub Python version of kick-test-leaf.llsp3 (2026-12-18). Upload to slot 19 ONLY (spike_run clears it first):
#   let it finish:   uv run --with bleak tools/spike_run.py 19 tools/kick_test_leaf.py
#   stop mid-move:   uv run --with bleak tools/spike_run.py 19 tools/kick_test_leaf.py 3.5
# Same steps as the Word Blocks test: pair B+A, then move forward 55 cm at 50%. Logs both drive motors every 10 ms
# from program start until shortly after the move starts, then prints the log and whether a wheel went backward.
# Forward = A positive, B negative (AGENTS.md section 6), so a backward kick shows as A negative and/or B positive.
import runloop, motor_pair, motor, time
from hub import port

PAUSE_MS = 1000           # wait before pairing and before moving (like kick-test-leaf-staged); 0 = no waits
SAMPLE_MS = 10
LOG_AFTER_MOVE_MS = 600   # keep logging this long after the move starts, then print (a start kick comes before this)
MOVE_CM, SPEED_PCT = 55, 50     # Leaf cutters' first move
CM_PER_ROTATION = 17.5          # what the Word Blocks move block assumes by default
DEG_PER_S_AT_100 = 1050         # large motor estimate, same as tools/test_turn.py
KICK_DEG = 5                    # backward wheel turn counted as a kick (about 0.3 cm)

t0 = time.ticks_ms()
a0, b0 = motor.relative_position(port.A), motor.relative_position(port.B)
stage = "start"
move_started = None
done = False
rows = []   # (ms since start, stage, A moved, B moved, A speed, B speed), only when something changed


def now():
    return time.ticks_diff(time.ticks_ms(), t0)


async def sample():
    last = None
    while not done:
        row = (stage, motor.relative_position(port.A) - a0, motor.relative_position(port.B) - b0,
               motor.velocity(port.A), motor.velocity(port.B))
        if row != last:
            rows.append((now(),) + row)
            last = row
        await runloop.sleep_ms(SAMPLE_MS)


async def report():
    global done
    while move_started is None or now() < move_started + LOG_AFTER_MOVE_MS:
        await runloop.sleep_ms(SAMPLE_MS)
    done = True
    print("t_ms stage A_deg B_deg A_deg/s B_deg/s  (degrees moved since program start)")
    for r in rows:
        print(*r)
    worst_a = min(rows, key=lambda r: r[2])
    worst_b = max(rows, key=lambda r: r[3])
    if worst_a[2] <= -KICK_DEG or worst_b[3] >= KICK_DEG:
        print("KICK: A", worst_a[2], "deg at", worst_a[0], "ms (" + worst_a[1] + "), B", worst_b[3], "deg at",
              worst_b[0], "ms (" + worst_b[1] + ")")
    else:
        print("no kick: A min", worst_a[2], "B max", worst_b[3])


async def main():
    global stage, move_started
    print("start: A rel", a0, "abs", motor.absolute_position(port.A), "| B rel", b0, "abs", motor.absolute_position(port.B))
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
