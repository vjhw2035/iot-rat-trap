import csv, json, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont, ImageOps
inbox, review = Path(sys.argv[1]), Path(sys.argv[2])
done = {Path(r["path"]).parent.name for r in csv.DictReader(review.open(encoding="utf-8-sig"))}
items = []
for img in sorted((inbox / "target_rodent").glob("inat_*/*.jpg")):
    if img.parent.name in done: continue
    sp = json.loads(img.with_suffix(".json").read_text(encoding="utf-8"))["species"]
    items.append((sp, img.parent.name, img))
items.sort()
(inbox / "_sheets" / "new_list.txt").write_text("\n".join(f"{i+1}\t{f}" for i, (_, f, _) in enumerate(items)), encoding="utf-8")
T, COLS = 200, 8; font = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 14)
for page in range(0, len(items), 40):
    chunk = items[page:page + 40]; rows = (len(chunk) + COLS - 1) // COLS
    sheet = Image.new("RGB", (COLS * T, rows * (T + 40)), "white"); d = ImageDraw.Draw(sheet)
    for i, (sp, f, img) in enumerate(chunk):
        x, y = i % COLS * T, i // COLS * (T + 40)
        with Image.open(img) as im: sheet.paste(ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (T - 4, T - 4)), (x + 2, y + 2))
        d.text((x + 4, y + T), f"{page + i + 1}. {f}", fill="black", font=font); d.text((x + 4, y + T + 18), sp, fill="gray", font=font)
    sheet.save(inbox / "_sheets" / f"target_rodent_new_{page // 40 + 1}.jpg", quality=85)
print(len(items))
