"""PC stand-in for the ESP32: find RatTrap-Nano, subscribe to Result, trigger votes and decode notifications.
Usage: py -3.12 ble_test.py [count] [shots]   (shots 1..5 per vote; needs `pip install bleak`)
       py -3.12 ble_test.py baseline          (Trigger 0xB0: store the current view as the empty-trap baseline)
       py -3.12 ble_test.py clear             (Trigger 0xBF: forget the baseline)
On the Mac run it from the Terminal app (run_ble_test.command): inside Claude macOS kills it (Bluetooth permission)."""
import asyncio, struct, sys, time
from bleak import BleakClient, BleakScanner
RESULT = "def84749-e8b0-4a99-9346-7d8c5a387aae"; TRIGGER = "a09c821f-8dab-418e-99b7-1cfcb3621cce"
LABELS = ["target_rodent", "non_target", "empty", "baseline_set", "baseline_cleared"]
SPECIAL = {"baseline": 0xB0, "clear": 0xBF}


async def main(count, value):
    dev = await BleakScanner.find_device_by_name("RatTrap-Nano", timeout=15)
    if dev is None:
        print("RatTrap-Nano not found"); return
    print("found", dev.address)
    got = asyncio.Queue()
    async with BleakClient(dev, timeout=20) as client:
        def on_result(_, data):
            # uint16 seq, uint8 label, uint8 score, uint16 total ms, uint8 shots, uint8 target votes
            got.put_nowait((*struct.unpack("<HBBHBB", data), time.monotonic()))
        await client.start_notify(RESULT, on_result)
        for _ in range(count):
            start = time.monotonic()
            await client.write_gatt_char(TRIGGER, bytes([value]), response=True)
            seq, label, score, ms, n, votes, end = await asyncio.wait_for(got.get(), 60)
            name = LABELS[label] if label < len(LABELS) else f"label {label}"
            if label >= 3:
                extra = f"baseline mean brightness {score}" if label == 3 else ""
                print(f"seq {seq}: {name} {extra}, trigger->notify {end - start:.1f}s")
            else:
                print(f"seq {seq}: {name}, mean target {score / 255:.3f}, "
                      f"votes {votes}/{n}, inference {ms} ms, trigger->notify {end - start:.1f}s")


if len(sys.argv) > 1 and sys.argv[1] in SPECIAL:
    asyncio.run(main(1, SPECIAL[sys.argv[1]]))
else:
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 3, int(sys.argv[2]) if len(sys.argv) > 2 else 3))
