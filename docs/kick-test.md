# Kick test (backward jerk at program start)

Two slot-19 test programs built from `competition/Leaf cutters v2 same gyro.llsp3` (the program where the kick shows up most, about 60% of starts). Both keep its exact first blocks and end by themselves. Built by `tools/build_kick_test.py`; the competition file is unchanged.

| File | What it runs |
|---|---|
| `kick-test-leaf.llsp3` | when program starts → set movement motors B+A → set movement speed 50% → move forward 55 cm. Also keeps Leaf cutters' empty second `when program starts`. |
| `kick-test-leaf-staged.llsp3` | The same, with `wait 1 seconds` after each of the first three blocks. A kick about 1 s after Start follows the start itself, about 2 s follows `set movement motors`, about 3 s follows `set movement speed`. |

Both open in the SPIKE app with no errors (checked 2026-12-18). Neither has run on the robot.

## Automatic run (no hands)

`tools/kick_auto.py` starts the slot-19 program over Bluetooth again and again, stops every second run part-way (like the centre button), logs both drive motors every 50 ms, and prints which starts turned a wheel backward, grouped by how the previous run ended.

1. Once: prop the robot up so the back wheels spin freely (it drives 55 cm per run, so it can't stay on the floor).
2. Once: in the SPIKE app open `kick-test-leaf.llsp3`, check it shows slot 19, download, then quit the app.
3. Run `uv run --with bleak tools/kick_auto.py` (20 runs, about 2 minutes). It only starts and stops slot 19; it never uploads or clears anything and refuses slots 0-9.

Output: a table (run, previous run, A and B degrees backward, kick yes/no), a summary such as `finished: 0/10, stopped: 6/10`, and a CSV log in `test-results/`. It measures wheel angle from the motors' absolute position, so a counter reset at program start can't look like a kick. Limit: with the wheels in the air there is no robot weight, so a "no kick" result there does not clear the floor case.

## How to run by hand

Needs about 1 m of clear floor in front of the robot. No mat needed.

1. In the SPIKE app, open `kick-test-leaf.llsp3` and check the slot shows **19** before downloading.
2. Stand a phone at wheel height, about 30 cm to the side, filming the back wheel. Put tape on the floor just behind that wheel.
3. Turn the hub off and on, then do 10 starts from the hub button (start 1 is the first after power-on). Odd starts: let the program finish. Even starts: press the centre button about 1 s into the move. Put the robot back on the tape each time.
4. If kicks show up, repeat with `kick-test-leaf-staged.llsp3`.

Optional: log the motors at the same time with `uv run --with bleak tools/spike_watch.py 900 50`. A 1-3 cm kick is about 18-53 degrees of wheel turn, with A going negative and B positive.

## Python version (after the Word Blocks test)

`tools/kick_test_leaf.py` does the same on the hub in Python: pair B+A, then move forward 55 cm at 50%, with a 1 s wait before pairing and before moving (`PAUSE_MS`; set 0 for no waits). It logs both motors every 10 ms and prints `KICK: ...` or `no kick` with the time and step. Upload it to slot 19 only; `spike_run.py` clears that slot first and starts the program from the PC, which prints the log.

| Run | Command |
|---|---|
| Let it finish | `uv run --with bleak tools/spike_run.py 19 tools/kick_test_leaf.py` |
| Stop it mid-move | `uv run --with bleak tools/spike_run.py 19 tools/kick_test_leaf.py 3.5` |

If Python kicks too, the cause is below Word Blocks (motors or firmware). If only Word Blocks kicks, it is in how Word Blocks starts the motors.

## Log

| Start | File | Previous run finished or stopped? | Kick? | About how far | Notes |
|---|---|---|---|---|---|
| 1 | | | | | |
