"""Automatic kick test: starts a slot-19 program over and over through Bluetooth, logs both drive motors,
and reports which starts turned a wheel backward. Nothing to press on the hub.

Setup once: prop the robot up so the back wheels spin freely, download the test program to slot 19
(SPIKE app: open kick-test-leaf.llsp3, check it shows slot 19, download), then quit the SPIKE app.
Usage: uv run --with bleak tools/kick_auto.py [runs] [slot] [--mode clean|alternating] [--tag LABEL] [--after-power-on]
       (defaults: 20 runs, slot 19, --mode clean)
--mode clean (default): every run finishes by itself (back-to-back clean runs).
--mode alternating: odd runs finish by themselves; even runs are stopped STOP_AFTER_S after the start
  (like the centre button). Optional only: the coach reported on 2026-12-18 that kicks did NOT follow
  runs stopped with the button.
--tag LABEL: free label written to the CSV and the summary, e.g. --tag floor or --tag after-power-on.
--after-power-on: same as --tag after-power-on. Turn the hub off and on just before running, to test
  whether the first start after power-on kicks. The script cannot power-cycle the hub itself.
Battery % is recorded as background information only.
Reports wheel A and wheel B separately.
Only starts and stops slot 19. Never uploads or clears anything.
Log: test-results/kick-auto-<date>-<time>.csv (time, A and B degrees turned, A and B power, run start,
battery %, tag), rows in time order. To keep a log, copy it to docs/investigations/logs/ (tracked by git)."""
import argparse, asyncio, csv, os, sys, time
import cobs
from messages import (InfoRequest, InfoResponse, DeviceNotificationRequest, DeviceNotification, ProgramFlowRequest,
                      ProgramFlowResponse, ProgramFlowNotification, deserialize)

SERVICE = "0000fd02-0000-1000-8000-00805f9b34fb"
RX = "0000fd02-0001-1000-8000-00805f9b34fb"
TX = "0000fd02-0002-1000-8000-00805f9b34fb"
PORT_A, PORT_B = 0, 1
INTERVAL_MS = 50          # motor readings asked from the hub
STOP_AFTER_S = 1.2        # stopped runs: about half-way through Leaf cutters' 55 cm move
FINISH_TIMEOUT_S = 15     # a run that has not ended by itself by then is stopped
PAUSE_S = 3               # still time between runs
KICK_WINDOW_S = 1.0       # look for backward motion this long after each start
KICK_DEG = 5              # backward wheel turn counted as a kick (forward = A up, B down)


def wrap_step(last, now):
    """Change between two absolute readings (-180..179), taking the short way round."""
    return (now - last + 180) % 360 - 180


def stop_planned(mode, n):
    """True if run n is stopped part-way on purpose (only in alternating mode: even runs)."""
    return mode == "alternating" and n % 2 == 0


def end_state(planned_stop, ended_by_itself):
    """How a run ended: finished, stopped (planned stop in alternating mode), or timeout_stopped
    (not finished within FINISH_TIMEOUT_S, then stopped by command)."""
    if ended_by_itself:
        return "finished"
    return "stopped" if planned_stop else "timeout_stopped"


def backward(samples, t_start):
    """(A, B) backward turn in degrees in the window after t_start, from the last reading before it; None if no data.
    A backward is negative, B backward is positive. Uses absolute angles, so a position reset at program start can't fake a kick."""
    before = [s for s in samples if s[0] < t_start]
    window = [s for s in samples if t_start <= s[0] <= t_start + KICK_WINDOW_S]
    if not before or not window:
        return None
    _, a0, b0 = before[-1][:3]
    return min(0, min(s[1] - a0 for s in window)), max(0, max(s[2] - b0 for s in window))


def wheel_summary(results):
    """results: list of (A back, B back) or None. Per-wheel counts and worst backward degrees."""
    data = [r for r in results if r is not None]
    a_kicks = [r[0] for r in data if r[0] <= -KICK_DEG]
    b_kicks = [r[1] for r in data if r[1] >= KICK_DEG]
    return {
        "runs": len(data),
        "A_kicks": len(a_kicks), "A_worst": min([r[0] for r in data], default=0),
        "B_kicks": len(b_kicks), "B_worst": max([r[1] for r in data], default=0),
        "both": sum(1 for r in data if r[0] <= -KICK_DEG and r[1] >= KICK_DEG),
        "either": sum(1 for r in data if r[0] <= -KICK_DEG or r[1] >= KICK_DEG),
        "A_only": sum(1 for r in data if r[0] <= -KICK_DEG and r[1] < KICK_DEG),
        "B_only": sum(1 for r in data if r[0] > -KICK_DEG and r[1] >= KICK_DEG),
    }


def csv_rows(samples, starts, tag):
    """All CSV rows in time order: motor samples, plus one marker row per run start."""
    rows = [(s[0], 1, [f"{s[0]:.3f}", *s[1:], "", "", ""]) for s in samples]
    rows += [(t, 0, [f"{t:.3f}", "", "", "", "", n, "" if pct is None else pct, tag]) for n, t, _, pct in starts]
    rows.sort(key=lambda r: (r[0], r[1]))   # a start marker comes before samples with the same time
    return [r[2] for r in rows]


async def run(runs, slot, mode="clean", tag=""):
    if slot != 19:
        raise ValueError("Kick tests only run in slot 19")
    from bleak import BleakScanner, BleakClient
    hub = await BleakScanner.find_device_by_filter(lambda d, a: SERVICE in a.service_uuids, timeout=10)
    if hub is None:
        sys.exit("NO HUB FOUND (quit the SPIKE app, press the hub's Bluetooth button)")
    samples, angle, last_abs = [], {}, {}   # samples: (t, A deg, B deg, A power, B power)
    battery = {}   # "pct": last battery % the hub reported
    waiting, stopped = {}, asyncio.Event()
    t0 = time.monotonic()
    async with BleakClient(hub) as client:
        buf = bytearray()

        def on_data(_, data):
            buf.extend(data)
            while 0x02 in buf:
                i = buf.index(0x02)
                frame = bytes(buf[: i + 1]); del buf[: i + 1]
                try:
                    msg = deserialize(cobs.unpack(frame))
                except Exception:
                    continue
                if isinstance(msg, DeviceNotification):
                    power = {}
                    for name, v in msg.messages:
                        if name == "Battery":
                            battery["pct"] = v[1]
                        if name == "Motor" and v[1] in (PORT_A, PORT_B):
                            p = v[1]
                            angle[p] = angle.get(p, 0) + (wrap_step(last_abs[p], v[3]) if p in last_abs else 0)
                            last_abs[p], power[p] = v[3], v[4]
                    if len(power) == 2:
                        samples.append((time.monotonic() - t0, angle[PORT_A], angle[PORT_B], power[PORT_A], power[PORT_B]))
                elif isinstance(msg, ProgramFlowNotification) and msg.stop:
                    stopped.set()
                fut = waiting.pop(msg.ID, None)
                if fut and not fut.done():
                    fut.set_result(msg)

        await client.start_notify(TX, on_data)
        info = None

        async def request(msg, resp):
            fut = asyncio.get_running_loop().create_future()
            waiting[resp.ID] = fut
            frame = cobs.pack(msg.serialize())
            size = info.max_packet_size if info else len(frame)
            for i in range(0, len(frame), size):
                await client.write_gatt_char(RX, frame[i : i + size], response=False)
            return await asyncio.wait_for(fut, 5)

        info = await request(InfoRequest(), InfoResponse)
        print(f"hub {hub.name}, firmware {info.firmware_major}.{info.firmware_minor}.{info.firmware_build}", flush=True)
        await client.write_gatt_char(RX, cobs.pack(DeviceNotificationRequest(INTERVAL_MS).serialize()), response=False)
        await asyncio.sleep(PAUSE_S)
        if not samples:
            sys.exit("no motor readings from ports A and B")

        starts = []   # (run, t, how it ended)
        for n in range(1, runs + 1):
            stopped.clear()
            t, pct = time.monotonic() - t0, battery.get("pct")
            if not (await request(ProgramFlowRequest(stop=False, slot=slot), ProgramFlowResponse)).success:
                sys.exit(f"hub refused to start slot {slot}: is the test program downloaded there?")
            planned = stop_planned(mode, n)
            if planned:
                await asyncio.sleep(STOP_AFTER_S)
            else:
                try:
                    await asyncio.wait_for(stopped.wait(), FINISH_TIMEOUT_S)
                except asyncio.TimeoutError:
                    pass
            ended = end_state(planned, stopped.is_set())
            if not stopped.is_set():
                await request(ProgramFlowRequest(stop=True, slot=slot), ProgramFlowResponse)
            starts.append((n, t, ended, pct))
            print(f"run {n}/{runs}: {ended}", flush=True)
            await asyncio.sleep(PAUSE_S)

    os.makedirs("test-results", exist_ok=True)
    log = os.path.join("test-results", time.strftime("kick-auto-%Y%m%d-%H%M%S.csv"))
    with open(log, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "A_deg", "B_deg", "A_power", "B_power", "run_started", "battery_pct", "tag"])
        w.writerows(csv_rows(samples, starts, tag))

    print(f"\nmode: {mode}" + (f", tag: {tag}" if tag else ""))
    print("run  battery  this run ended   previous run     A back  A kick   B back  B kick   kick")
    results = []
    for n, t, ended, pct in starts:
        prev = starts[n - 2][2] if n > 1 else "none (first)"
        b = backward(samples, t)
        results.append(b)
        if b is None:
            cols = "    -       -        -       -  no data"
        else:
            a_kick = "YES" if b[0] <= -KICK_DEG else "no"
            b_kick = "YES" if b[1] >= KICK_DEG else "no"
            cols = (f"{b[0]:>6}  {a_kick:<5}  {b[1]:>+6}  {b_kick:<5}  "
                    + ("YES" if "YES" in (a_kick, b_kick) else "no"))
        print(f"{n:>3}  {pct if pct is not None else '?':>6}%  {ended:<15}  {prev:<15}  " + cols)
    ws = wheel_summary(results)
    print(f"\nwheel A: kicked on {ws['A_kicks']}/{ws['runs']} starts, worst backward {ws['A_worst']} deg")
    print(f"wheel B: kicked on {ws['B_kicks']}/{ws['runs']} starts, worst backward {ws['B_worst']:+} deg")
    print(f"either wheel: {ws['either']}/{ws['runs']}, both wheels: {ws['both']}, "
          f"A only: {ws['A_only']}, B only: {ws['B_only']}")
    ends = {}
    for _, _, ended, _ in starts:
        ends[ended] = ends.get(ended, 0) + 1
    print("how runs ended:", ", ".join(f"{k}: {v}" for k, v in ends.items()))
    print("battery % is background information only.")
    print("log:", log)
    print("To keep a log in the repo, copy it to docs/investigations/logs/ (tracked by git).")


def parse_args(argv):
    ap = argparse.ArgumentParser(description="Automatic kick test for slot 19 (never uploads or clears).")
    ap.add_argument("runs", nargs="?", type=int, default=20)
    ap.add_argument("slot", nargs="?", type=int, choices=[19], default=19)
    ap.add_argument("--mode", choices=["clean", "alternating"], default="clean")
    ap.add_argument("--tag", default="")
    ap.add_argument("--after-power-on", action="store_true")
    a = ap.parse_args(argv)
    if a.after_power_on and not a.tag:
        a.tag = "after-power-on"
    return a


if __name__ == "__main__":
    args = parse_args(sys.argv[1:])
    asyncio.run(run(args.runs, args.slot, args.mode, args.tag))
