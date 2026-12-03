"""Stream the MegaDetector JSON; keep single-animal detections for wanted categories."""
import csv, re, sys
WANT = {"rat", "mouse", "cat", "hedgehog", "stoat", "weasel", "ferret", "blackbird", "thrush", "sparrow",
        "starling", "dunnock", "chaffinch", "magpie", "myna", "rabbit", "possum"}
src, out = sys.argv[1], sys.argv[2]
file_re = re.compile(r'"file": "([^"]+)"'); num = re.compile(r'-?[\d.]+(?:e-?\d+)?')
rows, cur, dets, buf, in_bbox, kept = [], None, [], [], False, 0
def flush():
    global kept
    if cur is None: return
    parts = cur.split("/")
    if len(parts) < 3 or parts[1] not in WANT: return
    animals = [d for d in dets if d[0] == "1" and d[1] >= 0.2]
    if len(animals) == 1 and animals[0][1] >= 0.6 and not any(d[0] != "1" and d[1] >= 0.2 for d in dets):
        c, conf, b = animals[0]; rows.append([cur, parts[0], parts[1], conf, *b]); kept += 1
cat = conf = None
with open(src, encoding="utf-8") as f:
    for line in f:
        s = line.strip()
        m = file_re.search(s)
        if m: flush(); cur, dets = m.group(1), []; continue
        if s.startswith('"category"'): cat = s.split('"')[3]
        elif s.startswith('"conf"'): conf = float(num.findall(s)[0])
        elif s.startswith('"bbox"'): in_bbox, buf = True, []
        elif in_bbox:
            if s.startswith("]"): in_bbox = False; dets.append((cat, conf, [float(v) for v in buf]))
            else: buf.append(s.rstrip(","))
    flush()
with open(out, "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["file", "site", "category", "conf", "x", "y", "w", "h"]); w.writerows(rows)
from collections import Counter
print(Counter(r[2] for r in rows))
