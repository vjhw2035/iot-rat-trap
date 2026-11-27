"""Drive the hub in simulation mode (kSimulate = true) over USB serial and print its log.

Usage: python hub_sim_test.py <ESP32 port, e.g. COM8> [commands]
Default commands 'sebetxeb': status, entry, B0 save, entry (expect empty), timer wake, BF clear, entry, B0 save.
Other hub commands: o = door opened by a person, c = toggle door switch, h = help.
Needs pyserial.
"""
import sys
import time

import serial

if len(sys.argv) < 2:
    sys.exit(__doc__)
PORT = sys.argv[1]
CMDS = sys.argv[2] if len(sys.argv) > 2 else 'sebetxeb'
STOP = ('sleep(sim)', 'baseline save:', 'baseline clear:', 'baseline refresh:', 'SIM: boots', 'SIM: door')

with serial.Serial(PORT, 115200, timeout=0.5) as s:
    time.sleep(1)
    s.reset_input_buffer()
    for c in CMDS:
        time.sleep(2)
        t0 = time.time()
        s.write(c.encode())
        while time.time() - t0 < 40:
            line = s.readline().decode(errors='replace').strip()
            if line:
                print(f'[{c}] {time.time() - t0:5.1f}s {line}', flush=True)
            if line.startswith(STOP):
                break
