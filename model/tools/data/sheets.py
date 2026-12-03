import json, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
inbox = Path(sys.argv[1]); out = inbox / "_sheets"; out.mkdir(exist_ok=True)
T, COLS, PER = 200, 8, 40
font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 14)
for label in ("target_rodent", "non_target"):
    items = []
    for img in sorted((inbox / label).glob("inat_*/*.jpg")):
        species = json.loads(img.with_suffix(".json").read_text(encoding="utf-8"))["species"]
        items.append((img, img.parent.name, species))
    items.sort(key=lambda t: (t[2], t[1]))
    for page in range(0, len(items), PER):
        chunk = items[page:page + PER]
        rows = (len(chunk) + COLS - 1) // COLS
        sheet = Image.new("RGB", (COLS * T, rows * (T + 40)), "white")
        d = ImageDraw.Draw(sheet)
        for i, (img, folder, species) in enumerate(chunk):
            x, y = i % COLS * T, i // COLS * (T + 40)
            with Image.open(img) as im:
                sheet.paste(ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (T - 4, T - 4)), (x + 2, y + 2))
            d.text((x + 4, y + T), f"{page + i + 1}. {folder}", fill="black", font=font)
            d.text((x + 4, y + T + 18), species, fill="gray", font=font)
        path = out / f"{label}_{page // PER + 1}.jpg"
        sheet.save(path, quality=85); print(path.name, len(chunk))
