"""Build data/processed_synth02: natural photos + composites on the real trap backgrounds (11-30), cropped like the
11-30 board firmware. Design: D:\\study\\2026_2_final_exam\\IoT\\project\\camera\\RETRAIN_SYNTH02.md (section 4).

    .venv\\Scripts\\python.exe tools/experiments/synth_dataset02.py <backgrounds dir with masks.json> [copies]
Uses every bg*.jpg listed in masks.json (bowl and floor polygons). Per composite:
  background: shift +-12 px, rotate +-4 deg, scale 0.93-1.07 (edge pixels fill the border; masks move along)
  animal (rembg cutout of a train/val photo): contrast 0.7-1.3, rotate +-25 deg, mirrored half the time,
    height squashed 0.7-1.0, longer side 15-60% of 240 px (final angle: 25-70%)
  place: floor beside/in front of the bowl 40%, in the bowl 25% (the bowl's lower third covers it),
    on the bowl 15%, behind the bowl 20% (the bowl is drawn back over it); feet inside the floor polygon
  light: brightness 0.6-1.3, contrast 0.7-1.3 for baseline and scene alike, sensor noise drawn separately
  board: baseline = the moved background -> RGB565 -> 40x30 -> board_crop.find_change -> luma crop saved
    at its native size (160-240 px). Empty -> skipped and counted. Background weights: final 20% each.
Split and group stay those of the source photo. synth-01 composites are not used.
"""
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_crop  # noqa: E402
from board_crop import find_change  # noqa: E402
from synth_trap import ROOT, good_cutout, luma, rgb565, thumbnail  # noqa: E402
from common import pixel_digest  # noqa: E402

BG_DIR = Path(sys.argv[1])
COPIES = int(sys.argv[2]) if len(sys.argv) > 2 else 2
# 11-30 synth-03: tighter board crop, e.g. "... 2 128 1 synth03" (min side px, margin cells, name)
board_crop.MIN_ROI = int(sys.argv[3]) if len(sys.argv) > 3 else board_crop.MIN_ROI
board_crop.MARGIN = int(sys.argv[4]) if len(sys.argv) > 4 else board_crop.MARGIN
NAME = sys.argv[5] if len(sys.argv) > 5 else "synth02"
DATA = ROOT / "data"
OUT = DATA / f"processed_{NAME}"
SYNTH = DATA / NAME
W, H = 320, 240
MODES = [("floor", 0.40), ("in_bowl", 0.25), ("on_bowl", 0.15), ("behind", 0.20)]


def poly_mask(points):
    img = Image.new("L", (W, H), 0)
    ImageDraw.Draw(img).polygon([tuple(p) for p in points], fill=1)
    return np.asarray(img, bool)


def warp(rgb, masks, rng):
    """Similarity transform about the centre; output pixel -> source pixel, coordinates clipped (edge fill)."""
    ang = np.deg2rad(rng.uniform(-4, 4))
    s = rng.uniform(0.93, 1.07)
    tx, ty = rng.uniform(-12, 12), rng.uniform(-12, 12)
    cx, cy = W / 2, H / 2
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u, v = (xx - cx - tx) / s, (yy - cy - ty) / s
    sx = np.cos(ang) * u + np.sin(ang) * v + cx
    sy = -np.sin(ang) * u + np.cos(ang) * v + cy
    sx, sy = np.clip(sx, 0, W - 1), np.clip(sy, 0, H - 1)
    x0, y0 = np.floor(sx).astype(int), np.floor(sy).astype(int)
    x1, y1 = np.minimum(x0 + 1, W - 1), np.minimum(y0 + 1, H - 1)
    fx, fy = (sx - x0)[..., None], (sy - y0)[..., None]
    out = (rgb[y0, x0] * (1 - fx) * (1 - fy) + rgb[y0, x1] * fx * (1 - fy)
           + rgb[y1, x0] * (1 - fx) * fy + rgb[y1, x1] * fx * fy)
    ri, rj = np.rint(sy).astype(int), np.rint(sx).astype(int)
    return out, {k: m[ri, rj] for k, m in masks.items()}


def pose(cut, frac, rng):
    a = np.asarray(cut)[..., 3]
    ys, xs = np.nonzero(a > 127)
    cut = cut.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    if rng.random() < 0.5:
        cut = ImageOps.mirror(cut)
    cut = cut.resize((cut.width, max(1, round(cut.height * rng.uniform(0.7, 1.0)))), Image.LANCZOS)
    cut = cut.rotate(rng.uniform(-25, 25), resample=Image.BICUBIC, expand=True)
    a = np.asarray(cut)[..., 3]
    ys, xs = np.nonzero(a > 127)
    cut = cut.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    k = frac * H / max(cut.size)
    return cut.resize((max(1, round(cut.width * k)), max(1, round(cut.height * k))), Image.LANCZOS)


def place(scene, cut, mode, bowl, floor, rng):
    """Feet (bottom centre) on the floor; returns the composite or None if no spot fits in 300 tries."""
    by, bx = np.nonzero(bowl)
    if not len(by):
        return None
    bx0, bx1, by0, by1 = bx.min(), bx.max(), by.min(), by.max()
    bh = by1 - by0 + 1
    w, h = cut.size
    alpha = np.asarray(cut)[..., 3].astype(np.float32)[..., None] / 255
    rgba = np.asarray(cut)[..., :3].astype(np.float32)
    for _ in range(300):
        if mode == "behind":
            fx, fy = rng.randint(bx0, bx1), rng.randint(max(0, by0 - 25), by0 + bh // 3)
        elif mode in ("in_bowl", "on_bowl"):
            fx = rng.randint(bx0, bx1)
            lo, hi = (by0 + bh * 2 // 5, by1) if mode == "in_bowl" else (by0, by0 + bh // 2)
            fy = rng.randint(lo, hi)
        else:
            fx, fy = rng.randint(0, W - 1), rng.randint(0, H - 1)
        if not (0 <= fx < W and 0 <= fy < H) or not floor[fy, fx]:
            continue
        if mode in ("in_bowl", "on_bowl") and not bowl[fy, fx]:
            continue
        if mode == "floor" and (bowl[fy, fx] or fy < by0 + bh * 0.3):
            continue
        x, y = fx - w // 2, fy - h
        if x < 0 or y < 0 or x + w > W or fy >= H:
            continue
        img = scene.copy()
        region = img[y:y + h, x:x + w]
        region[:] = region * (1 - alpha) + rgba * alpha
        cover = np.zeros((H, W), bool)
        if mode == "behind":
            cover = bowl
        elif mode == "in_bowl":
            cover = bowl & (np.arange(H)[:, None] > by0 + bh * 2 / 3)
        img[cover] = scene[cover]
        visible = (alpha[..., 0] > 0.5) & ~cover[y:y + h, x:x + w]
        if visible.sum() < 0.25 * (alpha > 0.5).sum():
            continue
        animal = np.zeros((H, W), bool)
        animal[y:y + h, x:x + w] = visible
        return img, animal
    return None


def light(rgb, b, c, noise, rng_np):
    mean = rgb.mean()
    out = (rgb - mean) * c + mean
    out = out * b + rng_np.normal(0, noise, rgb.shape)
    return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def main():
    rng, rng_np = random.Random(11), np.random.default_rng(11)
    spec = json.loads((BG_DIR / "masks.json").read_text(encoding="utf-8"))
    bgs = []
    for name in sorted(n for n in spec if not n.startswith("_") and (BG_DIR / n).exists()):
        rgb = np.asarray(Image.open(BG_DIR / name).convert("RGB")).astype(np.float32)
        final = "final" in name
        bgs.append({"name": name, "rgb": rgb, "final": final, "sizes": (0.25, 0.70) if final else (0.15, 0.60),
                    "masks": {"bowl": poly_mask(spec[name]["bowl"]), "floor": poly_mask(spec[name]["floor"])}})
    n_final = sum(b["final"] for b in bgs)
    weights = [0.6 / n_final if b["final"] else 0.4 / (len(bgs) - n_final) for b in bgs]
    meta = json.loads((DATA / "processed/dataset.json").read_text(encoding="utf-8"))
    with (DATA / "processed/manifest.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = [dict(r, path="raw/" + r["path"]) for r in csv.DictReader(f)]
    stat, samples, info = Counter(), [], []
    for split in ("train", "val"):
        cut_dir = Path(rf"D:\IoT_tools\synth\cutouts_{split}")
        for c in csv.DictReader(open(cut_dir / "cutouts.csv", encoding="utf-8")):
            if not good_cutout(c):
                stat["skip bad cutout"] += 1
                continue
            src = Image.open(c["path"]).convert("RGBA")
            for k in range(COPIES):
                bg = rng.choices(bgs, weights)[0]
                moved, m = warp(bg["rgb"], bg["masks"], rng)
                rgb = ImageEnhance.Contrast(src.convert("RGB")).enhance(rng.uniform(0.7, 1.3))
                animal = pose(Image.merge("RGBA", (*rgb.split(), src.split()[3])), rng.uniform(*bg["sizes"]), rng)
                mode = rng.choices([mm for mm, _ in MODES], [p for _, p in MODES])[0]
                placed = place(moved, animal, mode, m["bowl"], m["floor"], rng)
                if placed is None and mode != "floor":
                    mode = "floor"
                    placed = place(moved, animal, mode, m["bowl"], m["floor"], rng)
                if placed is None:
                    stat["skip no spot"] += 1
                    continue
                img, body = placed
                b, ct = rng.uniform(0.6, 1.3), rng.uniform(0.7, 1.3)
                base = rgb565(light(moved, b, ct, rng.uniform(0.5, 3.0), rng_np))
                frame = rgb565(light(img, b, ct, rng.uniform(0.5, 3.0), rng_np))
                roi = find_change(thumbnail(frame), thumbnail(base))
                if roi is None:
                    stat["skip judged empty"] += 1
                    continue
                x, y, side = roi
                crop = Image.fromarray(luma(frame[y:y + side, x:x + side]).astype(np.uint8), "L")
                rel = Path(NAME) / c["label"] / c["group"] / f"{Path(c['path']).stem}_s{k}.png"
                (DATA / rel).parent.mkdir(parents=True, exist_ok=True)
                crop.save(DATA / rel)
                rows.append({"path": rel.as_posix(), "label": c["label"], "group": c["group"], "split": split,
                             "pixel_sha256": pixel_digest(DATA / rel)})
                inside = body[y:y + side, x:x + side].sum()
                info.append({"path": rel.as_posix(), "bg": bg["name"].split("_")[0], "mode": mode,
                             "size": round(max(animal.size) / H, 3), "side": side,
                             "in_crop": round(inside / max(1, body.sum()), 3),  # share of the animal inside the crop
                             "fill": round(inside / side ** 2, 3)})  # share of the crop that is animal
                stat[f"{split} {c['label']}"] += 1
                stat[f"mode {mode}"] += 1
                stat[f"bg {bg['name'].split('_')[0]}"] += 1
                if len(samples) < 48 and rng.random() < 0.02:
                    view = Image.fromarray(frame.astype(np.uint8))
                    ImageDraw.Draw(view).rectangle((x, y, x + side - 1, y + side - 1), outline=(0, 255, 0))
                    ImageDraw.Draw(view).text((3, 3), f"{c['label'][:6]} {mode}", fill=(255, 255, 0))
                    samples.append(view)
    OUT.mkdir(exist_ok=True)
    with (OUT / "manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["path", "label", "group", "split", "pixel_sha256"])
        w.writeheader()
        w.writerows(rows)
    with (OUT / f"{NAME}_info.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(info[0]))
        w.writeheader()
        w.writerows(info)
    counts = {}
    for r in rows:
        counts.setdefault(r["split"], Counter())[r["label"]] += 1
    meta.update(source_root=str(DATA), counts={s: dict(v) for s, v in counts.items()},
                synth={"design": "RETRAIN_SYNTH02.md", "backgrounds": str(BG_DIR), "copies": COPIES,
                       "crop": {"min_roi": board_crop.MIN_ROI, "margin_cells": board_crop.MARGIN},
                       "added": sum(1 for r in rows if r["path"].startswith(f"{NAME}/")), "stats": dict(sorted(stat.items()))})
    (OUT / "dataset.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    sheet = Image.new("RGB", (W * 8, H * ((len(samples) + 7) // 8)))
    for i, s in enumerate(samples):
        sheet.paste(s, ((i % 8) * W, (i // 8) * H))
    sheet.save(OUT / f"{NAME}_examples.jpg", quality=85)
    print(json.dumps(meta["counts"]), json.dumps(meta["synth"]["stats"]))


main()
