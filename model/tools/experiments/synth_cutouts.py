"""Step 1 of the trap compositing test: cut the animals of one split out of their photos with rembg.

Runs in the rembg venv (not .venv: different onnx/numpy pins):
    D:\\IoT_tools\\rembg-venv\\Scripts\\python.exe tools/experiments/synth_cutouts.py [split] [out_dir]
Writes <out_dir>/<label>/<stem>.png (RGBA) and cutouts.csv (path, label, group, alpha_fraction).
Step 2: synth_trap.py (composite on an empty-trap photo, board pipeline, INT8 model).
"""
import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from rembg import new_session, remove

ROOT = Path(__file__).resolve().parents[2]
SPLIT = sys.argv[1] if len(sys.argv) > 1 else "test"
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else r"D:\IoT_tools\synth\cutouts")

session = new_session("u2net")
rows = [r for r in csv.DictReader(open(ROOT / "data/processed/manifest.csv", encoding="utf-8")) if r["split"] == SPLIT]
records = []
for i, r in enumerate(rows):
    out = OUT / r["label"] / (Path(r["path"]).stem + ".png")
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        remove(Image.open(ROOT / "data/raw" / r["path"]).convert("RGB"), session=session).save(out)
    alpha = np.asarray(Image.open(out))[..., 3]
    records.append({"path": out.as_posix(), "label": r["label"], "group": r["group"],
                    "alpha_fraction": round(float((alpha > 127).mean()), 4)})
    if i % 50 == 0:
        print(i, len(rows), flush=True)
with open(OUT / "cutouts.csv", "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(records[0]))
    w.writeheader()
    w.writerows(records)
print("done", len(records))
