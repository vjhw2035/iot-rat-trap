"""Step 2 of the trap compositing test: paste rembg cutouts into empty-trap photos and run the board pipeline.

    .venv\\Scripts\\python.exe tools/experiments/synth_trap.py <empty-trap photo dir> [cutouts dir] [out dir] [run dir]
The first photo (sorted) is the baseline; animals are pasted into the others (real frame-to-frame noise).
Per composite, as on the Nano (camera_capture.ino): RGB565 quantization -> 40x30 luma thumbnail -> median
offset, cells > 20, 4-neighbour rule, >= 3 cells else "empty" -> box + 3 cells margin, square 160..240 px ->
box average to 128 -> luma -> INT8 model (decision: target score >= 0.5). Also the old center-240 crop.
"""
import csv
import random
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from train import scores_int8, tf  # noqa: E402

ARGS = sys.argv[1:] if __name__ == "__main__" else []
BG_DIR = Path(ARGS[0]) if ARGS else None
CUT_DIR = Path(ARGS[1] if len(ARGS) > 1 else r"D:\IoT_tools\synth\cutouts")
OUT = Path(ARGS[2] if len(ARGS) > 2 else r"D:\IoT_tools\synth\result")
RUN = Path(ARGS[3]) if len(ARGS) > 3 else ROOT / "runs/a025-128-kd-01"
SIZES = (0.25, 0.4, 0.6)  # animal's longer side as a fraction of the 240 px frame height
W, H, CELL, OUT_PX = 320, 240, 8, 128
CELL_DIFF, MIN_CELLS, MARGIN, MIN_ROI, MAX_ROI = 20, 3, 3, 160, 240


def rgb565(rgb):  # what the board sees: 5/6/5 bits expanded back to 8 bits
    r, g, b = (rgb[..., 0] >> 3), (rgb[..., 1] >> 2), (rgb[..., 2] >> 3)
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], -1).astype(np.uint32)


def luma(rgb):
    return (rgb[..., 0] * 19595 + rgb[..., 1] * 38470 + rgb[..., 2] * 7471 + 32768) >> 16


def thumbnail(rgb):
    s = luma(rgb).reshape(H // CELL, CELL, W // CELL, CELL).sum(axis=(1, 3))
    return (s + CELL * CELL // 2) // (CELL * CELL)


def find_change(thumb, base):
    diff = thumb.astype(int) - base.astype(int)
    offset = int(np.sort(diff.ravel())[diff.size // 2])  # board: first d with cumulative count > half
    on = np.abs(diff - offset) > CELL_DIFF
    p = np.pad(on, 1)
    keep = on & (p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:])
    if keep.sum() < MIN_CELLS:
        return None
    ys, xs = np.nonzero(keep)
    px0, px1 = max(0, xs.min() - MARGIN) * CELL, min(W // CELL, xs.max() + 1 + MARGIN) * CELL
    py0, py1 = max(0, ys.min() - MARGIN) * CELL, min(H // CELL, ys.max() + 1 + MARGIN) * CELL
    side = int(np.clip(max(px1 - px0, py1 - py0), MIN_ROI, MAX_ROI))
    x = int(np.clip((px0 + px1) // 2 - side // 2, 0, W - side))
    y = int(np.clip((py0 + py1) // 2 - side // 2, 0, H - side))
    return x, y, side


def model_input(rgb, x, y, side):  # board's captureModelInput: integer-bin box average per channel, then luma
    crop = rgb[y:y + side, x:x + side]
    bins = np.arange(side) * OUT_PX // side
    out = np.zeros((OUT_PX, OUT_PX, 3), np.uint32)
    for c in range(3):
        s = np.zeros((OUT_PX, OUT_PX), np.uint64)
        np.add.at(s, (bins[:, None], bins[None, :]), crop[..., c])
        n = np.bincount(bins)[:, None] * np.bincount(bins)[None, :]
        out[..., c] = (s + n // 2) // n
    return luma(out).astype(np.float32)


def good_cutout(row):
    """rembg found an animal: 3-90% of the photo, and not a near-rectangle (box fill <= 80% = background patch)."""
    if not 0.03 <= float(row["alpha_fraction"]) <= 0.9:
        return False
    alpha = np.asarray(Image.open(row["path"]))[..., 3] > 127
    ys, xs = np.nonzero(alpha)
    return alpha.sum() / ((np.ptp(ys) + 1) * (np.ptp(xs) + 1)) <= 0.8


def paste(bg, cut, frac, rng):
    alpha = np.asarray(cut)[..., 3]
    ys, xs = np.nonzero(alpha > 127)
    cut = cut.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1))
    k = frac * H / max(cut.size)
    cut = cut.resize((max(1, round(cut.width * k)), max(1, round(cut.height * k))), Image.LANCZOS)
    x, y = rng.randint(0, W - cut.width), rng.randint(0, H - cut.height)
    img = bg.copy()
    img.paste(cut, (x, y), cut)
    return img, (x, y, x + cut.width, y + cut.height)


def main():
    bgs = [Image.open(p).convert("RGB") for p in sorted(BG_DIR.glob("*.jpg"))]
    base = thumbnail(rgb565(np.asarray(bgs[0])))
    it = tf.lite.Interpreter(model_content=(RUN / "model_int8.tflite").read_bytes())
    it.allocate_tensors()
    target = lambda g: float(scores_int8(it, np.repeat(g[..., None], 3, -1))[0])  # noqa: E731
    rng = random.Random(0)
    cuts = [r for r in csv.DictReader(open(CUT_DIR / "cutouts.csv", encoding="utf-8")) if good_cutout(r)]
    stat = defaultdict(lambda: defaultdict(int))
    OUT.mkdir(parents=True, exist_ok=True)
    rows, samples = [], []
    for e_i, bg in enumerate(bgs[1:]):  # empty frames: false "something here"?
        roi = find_change(thumbnail(rgb565(np.asarray(bg))), base)
        stat["empty frames"]["n"] += 1
        stat["empty frames"]["detected_empty"] += roi is None
    for i, r in enumerate(cuts):
        src = "NZ" if r["group"].startswith("nz_") else "iNat"
        for frac in SIZES:
            img, box = paste(bgs[1 + (i % (len(bgs) - 1))], Image.open(r["path"]).convert("RGBA"), frac, rng)
            rgb = rgb565(np.asarray(img))
            roi = find_change(thumbnail(rgb), base)
            center = target(model_input(rgb, (W - H) // 2, 0, H)) >= 0.5
            if roi is None:
                auto = "empty"
            else:
                auto = "target_rodent" if target(model_input(rgb, *roi)) >= 0.5 else "non_target"
            key = f"{src} {r['label']} {int(frac * 100)}%"
            s = stat[key]
            s["n"] += 1
            s["center_ok"] += ("target_rodent" if center else "non_target") == r["label"]
            s["auto_ok"] += auto == r["label"]
            s["auto_empty"] += auto == "empty"
            if roi:
                bx0, by0, bx1, by1 = box
                x, y, side = roi
                s["roi_covers"] += x <= bx0 and y <= by0 and x + side >= bx1 and y + side >= by1
            rows.append({"cutout": r["path"], "label": r["label"], "source": src, "size": frac, "box": box,
                         "roi": roi, "center": "target_rodent" if center else "non_target", "auto": auto})
            if len(samples) < 24 and i % 9 == 0:
                d = ImageDraw.Draw(img)
                if roi:
                    d.rectangle((roi[0], roi[1], roi[0] + roi[2] - 1, roi[1] + roi[2] - 1), outline=(0, 255, 0))
                d.text((3, 3), f"{r['label'][:6]} -> {auto[:6]}", fill=(255, 255, 0))
                samples.append(img)
    with open(OUT / "synth_results.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    sheet = Image.new("RGB", (W * 6, H * ((len(samples) + 5) // 6)))
    for k, s in enumerate(samples):
        sheet.paste(s, ((k % 6) * W, (k // 6) * H))
    sheet.save(OUT / "synth_examples.jpg", quality=85)
    print(f"{'group':28s} {'n':>4s} {'center':>7s} {'auto':>7s} {'empty':>6s} {'roi>=box':>8s}")
    for k in sorted(stat):
        s = stat[k]
        if k == "empty frames":
            print(f"empty frames: {s['detected_empty']}/{s['n']} judged empty")
            continue
        n = s["n"]
        print(f"{k:28s} {n:4d} {s['center_ok'] / n:7.0%} {s['auto_ok'] / n:7.0%} {s['auto_empty'] / n:6.0%}"
              f" {s['roi_covers'] / n:8.0%}")


if __name__ == "__main__":
    main()
