"""ESP32 대신 PC에서 RatTrap-Nano를 찾아 Result를 구독하고, 촬영을 시켜 알림을 해석한다.
사용법: py -3.12 ble_test.py [count] [shots]   (한 번에 1..5장, bleak 필요)
       py -3.12 ble_test.py baseline          (Trigger 0xB0, 지금 화면을 빈 트랩 기준으로 저장)
       py -3.12 ble_test.py clear             (Trigger 0xBF, 기준 삭제)"""
import asyncio, struct, sys, time
from bleak import BleakClient, BleakScanner
RESULT = "def84749-e8b0-4a99-9346-7d8c5a387aae"; TRIGGER = "a09c821f-8dab-418e-99b7-1cfcb3621cce"
# Result는 2바이트 [action, species]다. 11-27 규칙이고, 예전에는 순번·점수·표까지 8바이트였다.
DECISIONS = {(0x01, 1): "rat", (0x00, 2): "not a rat", (0xFE, 0): "empty", (0xFE, 0xFF): "fail"}
REPLIES = {0xB0: "baseline set, mean brightness", 0xBF: "baseline cleared", 0xB1: "baseline refresh (1 adopted)"}
SPECIAL = {"baseline": 0xB0, "clear": 0xBF}


async def main(count, value):
    dev = await BleakScanner.find_device_by_name("RatTrap-Nano", timeout=15)
    if dev is None:
        print("RatTrap-Nano not found"); return
    print("found", dev.address)
    got = asyncio.Queue()
    async with BleakClient(dev, timeout=20) as client:
        def on_result(_, data):
            got.put_nowait((*struct.unpack("<BB", data), time.monotonic()))
        await client.start_notify(RESULT, on_result)
        for _ in range(count):
            start = time.monotonic()
            await client.write_gatt_char(TRIGGER, bytes([value]), response=True)
            action, species, end = await asyncio.wait_for(got.get(), 60)
            if action in REPLIES:
                name = f"{REPLIES[action]} {species}"
            else:
                name = DECISIONS.get((action, species), "unknown")
            print(f"0x{action:02X}/{species}: {name}, trigger->notify {end - start:.1f}s")


if len(sys.argv) > 1 and sys.argv[1] in SPECIAL:
    asyncio.run(main(1, SPECIAL[sys.argv[1]]))
else:
    asyncio.run(main(int(sys.argv[1]) if len(sys.argv) > 1 else 3, int(sys.argv[2]) if len(sys.argv) > 2 else 3))
