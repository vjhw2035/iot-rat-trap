import sys
from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
root = Path(sys.argv[1]); out = root / "_sheets"; out.mkdir(exist_ok=True)
T, COLS = 200, 8; font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 14)
items = sorted(p for p in root.glob("*/nz_*/*.jpg"))
ir = 0
for page in range(0, len(items), 40):
    chunk = items[page:page + 40]; rows = (len(chunk) + COLS - 1) // COLS
    sheet = Image.new("RGB", (COLS * T, rows * (T + 40)), "white"); d = ImageDraw.Draw(sheet)
    for i, p in enumerate(chunk):
        x, y = i % COLS * T, i // COLS * (T + 40)
        with Image.open(p) as im:
            im = im.convert("RGB"); a = np.asarray(im.resize((64, 48)), dtype=float)
            gray = np.abs(a - a.mean(2, keepdims=True)).mean() < 4; ir += gray
            sheet.paste(ImageOps.fit(im, (T - 4, T - 4)), (x + 2, y + 2)); size = im.size
        d.text((x + 4, y + T), f"{page + i + 1}. {p.parent.parent.name}/{p.parent.name[3:]}", fill="black", font=font)
        d.text((x + 4, y + T + 18), f"{'IR 흑백' if gray else '컬러'} {size[0]}×{size[1]}", fill="gray", font=font)
    sheet.save(out / f"nz_{page // 40 + 1}.jpg", quality=85)
print(len(items), "images,", ir, "IR/grayscale")
