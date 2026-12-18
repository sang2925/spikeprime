"""Automatic kick test: starts a slot-19 program over and over through Bluetooth, logs both drive motors,
and reports which starts turned a wheel backward. Nothing to press on the hub.

Setup once: prop the robot up so the back wheels spin freely, download the test program to slot 19
(SPIKE app: open kick-test-leaf.llsp3, check it shows slot 19, download), then quit the SPIKE app.
Usage: uv run --with bleak tools/kick_auto.py [runs] [slot]      (defaults: 20 runs, slot 19)
Odd runs finish by themselves; even runs are stopped STOP_AFTER_S after the start (like the centre button).
Only starts and stops the chosen slot: never uploads or clears anything. Slots 0-9 are refused.
Log: test-results/kick-auto-<date>-<time>.csv (time, A and B degrees turned, A and B power)."""
import asyncio, csv, os, sys, time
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


def backward(samples, t_start):
    """(A, B) backward turn in degrees in the window after t_start, from the last reading before it; None if no data.
    A backward is negative, B backward is positive. Uses absolute angles, so a position reset at program start can't fake a kick."""
    before = [s for s in samples if s[0] < t_start]
    window = [s for s in samples if t_start <= s[0] <= t_start + KICK_WINDOW_S]
    if not before or not window:
        return None
    _, a0, b0 = before[-1][:3]
    return min(0, min(s[1] - a0 for s in window)), max(0, max(s[2] - b0 for s in window))


async def run(runs, slot):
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
            if n % 2 == 0:
                await asyncio.sleep(STOP_AFTER_S)
                ended = "finished" if stopped.is_set() else "stopped"
            else:
                try:
                    await asyncio.wait_for(stopped.wait(), FINISH_TIMEOUT_S)
                    ended = "finished"
                except asyncio.TimeoutError:
                    ended = "timed out"
            if not stopped.is_set():
                await request(ProgramFlowRequest(stop=True, slot=slot), ProgramFlowResponse)
            starts.append((n, t, ended, pct))
            print(f"run {n}/{runs}: {ended}", flush=True)
            await asyncio.sleep(PAUSE_S)

    os.makedirs("test-results", exist_ok=True)
    log = os.path.join("test-results", time.strftime("kick-auto-%Y%m%d-%H%M%S.csv"))
    with open(log, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["t_s", "A_deg", "B_deg", "A_power", "B_power", "run_started", "battery_pct"])
        for s in samples:
            w.writerow([f"{s[0]:.3f}", *s[1:], "", ""])
        for n, t, _, pct in starts:
            w.writerow([f"{t:.3f}", "", "", "", "", n, pct])

    print("\nrun  battery  previous run   A back  B back  kick")
    tally = {}
    for n, t, _, pct in starts:
        prev = starts[n - 2][2] if n > 1 else "none (first)"
        b = backward(samples, t)
        kick = "no data" if b is None else "YES" if b[0] <= -KICK_DEG or b[1] >= KICK_DEG else "no"
        print(f"{n:>3}  {pct if pct is not None else '?':>6}%  {prev:<13} " + ("    -       -  " if b is None else f"{b[0]:>6}  {b[1]:>+6}  ") + kick)
        k = tally.setdefault(prev, [0, 0])
        k[0] += kick == "YES"; k[1] += kick != "no data"
    print("\nkicks by how the previous run ended:", ", ".join(f"{p}: {k}/{c}" for p, (k, c) in tally.items()))
    print("log:", log)


if __name__ == "__main__":
    runs = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    slot = int(sys.argv[2]) if len(sys.argv) > 2 else 19
    if not 10 <= slot <= 19:  # 0-9 hold competition programs (coach, 2026-12-18)
        sys.exit(f"slot {slot} refused: slots 0-9 are competition programs, use 10-19 (tests: 19)")
    asyncio.run(run(runs, slot))
