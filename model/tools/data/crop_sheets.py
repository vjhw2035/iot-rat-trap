import random, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
root = Path(sys.argv[1]); out = root / "_sheets"; out.mkdir(exist_ok=True)
T, COLS = 160, 10; font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 12); rng = random.Random(1)
for key in ("rat", "mouse", "cat", "bird", "mustelid_hedgehog"):
    files = sorted(root.glob(f"*/nz_*/{key}_*.jpg")); pick = rng.sample(files, 40)
    sheet = Image.new("RGB", (COLS * T, 4 * (T + 18)), "white"); d = ImageDraw.Draw(sheet)
    for i, p in enumerate(pick):
        x, y = i % COLS * T, i // COLS * (T + 18)
        with Image.open(p) as im:  # model view: 96x96 gray, enlarged
            sheet.paste(ImageOps.fit(im, (96, 96), Image.Resampling.BOX).convert("L").resize((T - 4, T - 4), Image.Resampling.NEAREST), (x + 2, y + 2))
        d.text((x + 4, y + T - 2), f"{i+1}. {p.parent.name[3:]}", fill="black", font=font)
    sheet.save(out / f"{key}.jpg", quality=88); print(key, len(files))
