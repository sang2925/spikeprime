# Kick test (backward jerk at program start)

Two slot-19 test programs built from `competition/Leaf cutters v2 same gyro.llsp3` (the program where the kick shows up most, about 60% of starts). Both keep its exact first blocks and end by themselves. Built by `tools/build_kick_test.py`; the competition file is unchanged.

| File | What it runs |
|---|---|
| `kick-test-leaf.llsp3` | when program starts → set movement motors B+A → set movement speed 50% → move forward 55 cm. Also keeps Leaf cutters' empty second `when program starts`. |
| `kick-test-leaf-staged.llsp3` | The same, with `wait 1 seconds` after each of the first three blocks. A kick about 1 s after Start follows the start itself, about 2 s follows `set movement motors`, about 3 s follows `set movement speed`. |

Both open in the SPIKE app with no errors (checked 2026-12-18). Neither has run on the robot.

## What we know (coach, 2026-12-18)

- The kicks did **not** follow runs that were stopped with the centre button. So the tests no longer alternate finished and stopped runs by default.
- The hub is always charged to **100%** for practice and competition, so low battery is ruled out. Battery % is still logged as background information only.
- `videos/drift-2026-12-18/IMG_8426.MOV` (recorded 2026-12-07, no audio): the coach saw no kick or backward drift in any run.
- Still open: the first start after power-on, table/mat (competition vs home), placement.
- Report **wheel A and wheel B separately**: in the Leaf cutters (slot 8) video the left rear wheel jerked.

## Leaf cutters (slot 8) video: clunks while parked (shared 2026-12-18)

A 32 s clip of Leaf cutters (slot 8; the hub's 5x5 LED display looked like 5 on camera, confirmed by the coach as slot 8) showed backward jerks that were **not** at the start chime:

| Time | What happens |
|---|---|
| 0:02 | Start chime, slot 8 (Leaf cutters), robot drives out |
| 0:13 | Robot stops, parked at the mission model |
| 0:14 | The top attachment runs |
| 0:15, 0:19, 0:24 | Three mechanical clunks; each time the **left rear drive wheel** kicks backward a few degrees and the rear of the robot shifts back and slightly left |
| 0:25 | Planned reverse back to home |

**Hub slot 8 is a competition slot and must NOT be touched** (slots 0-9 are protected). Any check against the exact Leaf cutters file on the hub must be done by inspecting the `.llsp3` copies in the repo or a read-only copy shared by the coach, never by reading, downloading or changing anything on the hub.

To break a video into timestamped grids: `python3 tools/video_breakdown.py <video>`. Without times it finds sound spikes and sudden visual motion spikes (so silent jerks and silent clips are found too) and labels each time `audio`, `motion`, `audio+motion` or `manual`. Or give times: `python3 tools/video_breakdown.py <video> 15 19 24`.

## Automatic run (no hands)

`tools/kick_auto.py` starts the slot-19 program over Bluetooth again and again, logs both drive motors every 50 ms, and reports wheel A and wheel B separately.

1. Once: prop the robot up so the back wheels spin freely (it drives 55 cm per run, so it can't stay on the floor).
2. Once: in the SPIKE app open `kick-test-leaf.llsp3`, check it shows slot 19, download, then quit the app.
3. Run `uv run --with bleak tools/kick_auto.py` (20 runs, about 2 minutes). It only starts and stops slot 19; it never uploads or clears anything and refuses every other slot.

| Option | Meaning |
|---|---|
| (none) | `--mode clean`: every run finishes by itself (default) |
| `--mode alternating` | optional: even runs are stopped 1.2 s after the start, like the centre button |
| `--tag LABEL` | label written to the CSV and summary, e.g. `--tag floor` |
| `--after-power-on` | label `after-power-on`; turn the hub off and on just before, to test the first start after power-on |

Output: a table per run (battery, how this run ended, previous run, A backward degrees and A kick yes/no, B backward degrees and B kick yes/no), then per-wheel totals (A kicks and worst A backward, B kicks and worst B backward, either, both, A only, B only). How a run ended is `finished`, `stopped` (planned stop in alternating mode) or `timeout_stopped` (not finished within 15 s, then stopped by command). CSV log in `test-results/`, rows in time order. It measures wheel angle from the motors' absolute position, so a counter reset at program start can't look like a kick. Limits: with the wheels in the air there is no robot weight, so a "no kick" result there does not clear the floor case; and the program is started over Bluetooth, not with the hub button.

## How to run by hand

Needs about 1 m of clear floor in front of the robot. No mat needed.

1. In the SPIKE app, open `kick-test-leaf.llsp3` and check the slot shows **19** before downloading.
2. Stand a phone at wheel height, about 30 cm to the side, filming the back wheels (both if possible). Put tape on the floor just behind that wheel.
3. Turn the hub off and on, then do 10 starts from the hub button (start 1 is the first after power-on). Let every run finish by itself. Put the robot back on the tape each time.
4. If kicks show up, repeat with `kick-test-leaf-staged.llsp3`.

Optional: log the motors at the same time with `uv run --with bleak tools/spike_watch.py 900 50`. A 1-3 cm kick is about 18-53 degrees of wheel turn, with A going negative and B positive.

## Python version (after the Word Blocks test)

`tools/kick_test_leaf.py` does the same on the hub in Python: pair B+A, then move forward 55 cm at 50%. By default `PAUSE_MS = 0`, so there are no waits, the same immediate order as the Word Blocks start. For the staged version set `PAUSE_MS = STAGED_PAUSE_MS` (1000): 1 s before pairing and before moving.

It logs both motors every 10 ms: relative position, and the absolute position unwrapped into degrees since start. Kicks are detected from the **absolute** angle, so a reset of the relative counter at program start or at pairing cannot look like a kick. If a relative position changes differently from the absolute angle, the log marks it `counter reset (not wheel motion)`. It prints wheel A and wheel B separately (`wheel A: ...`, `wheel B: ...`) and then `KICK: A only / B only / A and B` or `no kick`.

Upload it to slot 19 only; `spike_run.py` clears that slot first and starts the program from the PC, which prints the log. A PC start over Bluetooth is still not exactly the same as a Word Blocks program started with the hub button.

| Run | Command |
|---|---|
| Let it finish | `uv run --with bleak tools/spike_run.py 19 tools/kick_test_leaf.py` |
| Stop it mid-move | `uv run --with bleak tools/spike_run.py 19 tools/kick_test_leaf.py 3.5` |

If both programs kick, look for something they share, such as motor pairing. If only Word Blocks kicks, try starting it over Bluetooth too. The start button and Bluetooth may change the timing. These tests alone cannot prove what caused the kick.

Test on the computer, no hub: `cd tools && python3 test_kick_test_leaf.py` (fake hub modules, includes the relative-reset case).

## Keeping logs

`test-results/` is git-ignored. To keep a log in the repo and share it, copy it to `docs/investigations/logs/` (tracked by git). Keep videos out of git (`videos/` is ignored).

## Log

| Start | File | First start after power-on? | Wheel A kick / backward | Wheel B kick / backward | About how far | Notes |
|---|---|---|---|---|---|---|
| 1 | | | | | | |
