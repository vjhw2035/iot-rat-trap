"""Build data/processed_synth: the original dataset plus trap-background composites cropped like the board.

    .venv\\Scripts\\python.exe tools/experiments/synth_dataset.py <empty-trap photo dir> [per-cutout copies]
Cutouts come from synth_cutouts.py (D:\\IoT_tools\\synth\\cutouts_train / cutouts_val). Each copy: animal
contrast x0.7-1.3, longer side 20-65% of the frame height, random position, pasted into one of the empty
frames (the first is the board baseline), whole frame brightness x0.75-1.25, RGB565 -> 40x30 comparison ->
board auto crop (camera_capture.ino findChange) -> luma crop saved at its native size (160-240 px) as a gray
PNG, mirrored half of the time. Group and split stay those of the source photo (no leakage). The original
manifest is untouched; the new one points at data/raw/... and data/synth/... under source_root = data.
"""
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageEnhance, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
from synth_trap import ROOT, find_change, good_cutout, luma, paste, rgb565, thumbnail  # noqa: E402
from common import pixel_digest  # noqa: E402  (scripts/ is on sys.path via synth_trap)

BG_DIR = Path(sys.argv[1])
COPIES = int(sys.argv[2]) if len(sys.argv) > 2 else 2
DATA = ROOT / "data"
OUT = DATA / "processed_synth"
SYNTH = DATA / "synth"


def main():
    rng = random.Random(7)
    bgs = [Image.open(p).convert("RGB") for p in sorted(BG_DIR.glob("*.jpg"))]
    base = thumbnail(rgb565(np.asarray(bgs[0])))
    meta = json.loads((DATA / "processed/dataset.json").read_text(encoding="utf-8"))
    with (DATA / "processed/manifest.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = [dict(r, path="raw/" + r["path"]) for r in csv.DictReader(f)]
    skipped = Counter()
    for split in ("train", "val"):
        cut_dir = Path(rf"D:\IoT_tools\synth\cutouts_{split}")
        for c in csv.DictReader(open(cut_dir / "cutouts.csv", encoding="utf-8")):
            if not good_cutout(c):
                skipped["bad cutout"] += 1
                continue
            cut = Image.open(c["path"]).convert("RGBA")
            for k in range(COPIES):
                animal = cut.copy()
                rgb = ImageEnhance.Contrast(animal.convert("RGB")).enhance(rng.uniform(0.7, 1.3))
                animal = Image.merge("RGBA", (*rgb.split(), animal.split()[3]))
                img, _ = paste(bgs[1 + rng.randrange(len(bgs) - 1)], animal, rng.uniform(0.2, 0.65), rng)
                img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.75, 1.25))
                frame = rgb565(np.asarray(img))
                roi = find_change(thumbnail(frame), base)
                if roi is None:
                    skipped["judged empty"] += 1
                    continue
                x, y, side = roi
                crop = Image.fromarray(luma(frame[y:y + side, x:x + side]).astype(np.uint8), "L")
                if rng.random() < 0.5:
                    crop = ImageOps.mirror(crop)
                rel = Path("synth") / c["label"] / c["group"] / f"{Path(c['path']).stem}_s{k}.png"
                (DATA / rel).parent.mkdir(parents=True, exist_ok=True)
                crop.save(DATA / rel)
                rows.append({"path": rel.as_posix(), "label": c["label"], "group": c["group"], "split": split,
                             "pixel_sha256": pixel_digest(DATA / rel)})
    OUT.mkdir(exist_ok=True)
    with (OUT / "manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["path", "label", "group", "split", "pixel_sha256"])
        w.writeheader()
        w.writerows(rows)
    counts = {}
    for r in rows:
        counts.setdefault(r["split"], Counter())[r["label"]] += 1
    meta.update(source_root=str(DATA), counts={s: dict(v) for s, v in counts.items()},
                synth={"backgrounds": str(BG_DIR), "copies": COPIES, "skipped": dict(skipped),
                       "added": sum(1 for r in rows if r["path"].startswith("synth/"))})
    (OUT / "dataset.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(meta["counts"]), json.dumps(meta["synth"]))


main()
