# LEGO SPIKE Prime robot programs and simulator

Word Blocks programs, notes and tools for an FLL team's SPIKE Prime robot (stock SPIKE 3 firmware), plus a browser simulator of the BIOGLOW table. `AGENTS.md` holds the full history, the file-editing rules and what has been tested on the robot.

## Layout

| Folder | Contents |
|---|---|
| `competition/` | Programs run at a tournament. Each `.llsp3` saves to its own hub slot (shown in the SPIKE app). |
| `archived-llsp3/` | `Team Template.llsp3` (start every new mission from a copy), tests such as `turn-test.llsp3`, older programs and backups. Never edit originals; save changes as a suffixed copy. |
| `docs/` | Run sheet, test notes, build guides. `reference/`: Prime Lessons guides. `investigations/`: video and route analyses. `archive/`: notes for older programs. |
| `simulator/` | Static browser simulator (no build step). Its own `README.md` covers settings and limits. |
| `tools/` | Python and JavaScript helpers: program builders, SPIKE-app open check, BLE hub tools, video breakdown. |
| `samples/` | Real SPIKE exports used as block-format references. Do not edit. |
| `paths/` | Path drawings from the older `tools/sim_path.py`. |

`videos/` and `test-results/` are git-ignored and stay local.

## Hub rules

- **Never touch slots 0-9.** They hold the competition programs. Temporary tests go in slot 19.
- Keep the `BA` movement pair. Do not swap cables.
- Uploads, slot clears and robot motion need the coach's explicit go-ahead.
- Change one number at a time and log each run.

## Commands

Run from the project root.

| Task | Command |
|---|---|
| Simulator (no-cache server) | `python3 tools/serve.py`, then open `http://localhost:8000/simulator/` |
| Simulator tests | `cd simulator && node --test tests/` |
| Watch the hub over BLE (read-only) | `uv run --with bleak tools/spike_watch.py <seconds> [interval_ms]` |
| Upload and run a Python script | `uv run --with bleak tools/spike_run.py 19 <script.py>` (overwrites that slot) |
| Video to timestamped frame grids | `python3 tools/video_breakdown.py <video> [seconds ...] [--crop lower\|full] [--fps N]` (needs ffmpeg) |

Hosted simulator: <https://sang2925.github.io/spikeprime/>. When `simulator/` scripts or styles change, bump the `?v=` string in `simulator/index.html` so GitHub Pages visitors don't get cached files.

Simulator results are estimates. Only a run on the real mat confirms a program.
