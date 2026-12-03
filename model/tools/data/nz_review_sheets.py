"""Flag near-duplicates within a site, then build dense model-view sheets of everything else."""
import sys
from collections import defaultdict
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
root = Path(sys.argv[1]); out = root / "_review"; out.mkdir(exist_ok=True)
files = sorted(p for p in root.glob("*/nz_*/*.jpg"))
thumbs = {}
for p in files:
    with Image.open(p) as im: thumbs[p] = np.asarray(ImageOps.fit(im, (24, 24), Image.Resampling.BOX).convert("L"), dtype=float)
by_site = defaultdict(list)
for p in files: by_site[p.parent].append(p)
dup = {}
for site, ps in by_site.items():
    kept = []
    for p in ps:
        hit = next((k for k in kept if np.abs(thumbs[p] - thumbs[k]).mean() < 6), None)
        if hit: dup[p] = hit
        else: kept.append(p)
rest = [p for p in files if p not in dup]
(out / "dups.txt").write_text("\n".join(f"{p.relative_to(root).as_posix()}\t{q.relative_to(root).as_posix()}" for p, q in dup.items()), encoding="utf-8")
(out / "list.txt").write_text("\n".join(f"{i+1}\t{p.relative_to(root).as_posix()}" for i, p in enumerate(rest)), encoding="utf-8")
T, COLS, ROWS = 120, 12, 8; font = ImageFont.truetype("C:/Windows/Fonts/malgunbd.ttf", 13)
per = COLS * ROWS
for page in range(0, len(rest), per):
    chunk = rest[page:page + per]; rows = -(-len(chunk) // COLS)
    sheet = Image.new("RGB", (COLS * T, rows * T), "white"); d = ImageDraw.Draw(sheet)
    for i, p in enumerate(chunk):
        x, y = i % COLS * T, i // COLS * T
        with Image.open(p) as im:
            sheet.paste(ImageOps.fit(im, (96, 96), Image.Resampling.BOX).convert("L").resize((T - 2, T - 2), Image.Resampling.BILINEAR).convert("RGB"), (x + 1, y + 1))
        key = p.stem.split("_")[0][:3]
        d.rectangle((x + 1, y + 1, x + 62, y + 16), fill="yellow"); d.text((x + 3, y + 1), f"{page+i+1} {key}", fill="black", font=font)
    sheet.save(out / f"r{page // per + 1:02d}.jpg", quality=85)
print("files", len(files), "dups", len(dup), "to review", len(rest), "sheets", -(-len(rest) // per))
