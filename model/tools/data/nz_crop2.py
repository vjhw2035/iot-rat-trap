"""Sample single-animal NZ Trailcams images spread over sites and bursts; save square crops around the MegaDetector box."""
import csv, io, random, sys, urllib.parse, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from PIL import Image
import numpy as np
index, out, prev = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
seen = {p.stem.split("_", 1)[1] for p in prev.glob("*/nz_*/*.jpg")}
BASE = "https://storage.googleapis.com/public-datasets-lila/nz-trailcams/"
PLAN = {"rat": ("target_rodent", ["rat"], 500), "mouse": ("target_rodent", ["mouse"], 400),
        "cat": ("non_target", ["cat"], 200),
        "bird": ("non_target", ["thrush", "blackbird", "dunnock", "chaffinch", "myna", "magpie", "starling", "sparrow"], 200),
        "mustelid_hedgehog": ("non_target", ["stoat", "weasel", "ferret", "hedgehog"], 500)}
FILL, MIN_REL, MAX_SIDE, MIN_CONF = 0.6, 0.18, 384, 0.85  # stricter than batch 1 to replace manual review
rows = defaultdict(lambda: defaultdict(list))
for r in csv.DictReader(index.open(encoding="utf-8")):
    if max(float(r["w"]), float(r["h"])) >= MIN_REL and float(r["conf"]) >= MIN_CONF and Path(r["file"]).stem not in seen:
        rows[r["category"]][r["site"]].append(r)
rng = random.Random(42); jobs = []
for key, (label, cats, n) in PLAN.items():
    by_site = defaultdict(list)
    for c in cats:
        for site, items in rows[c].items(): by_site[site] += items
    sites = sorted(by_site); per_site = max(1, -(-n // len(sites))); picked = []
    for site in sites:
        items = sorted(by_site[site], key=lambda r: r["file"])
        step = max(1, len(items) // per_site)
        picked += items[::step][:per_site]   # evenly spaced over the site: avoids burst near-duplicates
    rng.shuffle(picked)
    for r in picked[:n]: jobs.append((label, key, r))
    print(key, "sites", len(sites), "picked", min(n, len(picked)))
def work(job):
    label, key, r = job
    dest = out / label / f"nz_{r['site']}" / f"{key}_{Path(r['file']).stem}.jpg"
    if dest.exists(): return "skip"
    try:
        data = urllib.request.urlopen(BASE + urllib.parse.quote(r["file"]), timeout=60).read()
        im = Image.open(io.BytesIO(data)).convert("RGB")
    except Exception as e:
        return f"fail {e}"
    W, H = im.size; x, y, w, h = (float(r[k]) for k in "xywh")
    side = min(max(w * W, h * H) / FILL, W, H); cx, cy = (x + w / 2) * W, (y + h / 2) * H
    left = min(max(cx - side / 2, 0), W - side); top = min(max(cy - side / 2, 0), H - side)
    crop = im.crop((round(left), round(top), round(left + side), round(top + side)))
    if crop.width > MAX_SIDE: crop = crop.resize((MAX_SIDE, MAX_SIDE), Image.Resampling.BOX)
    g = np.asarray(crop.convert("L").resize((64, 64)), dtype=float)
    if g.std() < 14 or not 25 < g.mean() < 225: return "lowquality"   # washed out / too dark / flat
    dest.parent.mkdir(parents=True, exist_ok=True); crop.save(dest, quality=92)
    return "ok"
from collections import Counter
with ThreadPoolExecutor(8) as ex: print(Counter(s.split()[0] for s in ex.map(work, jobs)))
