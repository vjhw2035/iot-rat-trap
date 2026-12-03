"""Make a dataset variant by dropping rows from data/processed_synth (photos and splits stay the same).

    .venv\\Scripts\\python.exe tools/experiments/filter_dataset.py no_inat        -> data/processed_synth_no_inat
    .venv\\Scripts\\python.exe tools/experiments/filter_dataset.py no_inat_rat    -> data/processed_synth_no_inat_rat
no_inat: drop every iNaturalist row (daytime photos, both classes; raw and trap composites).
no_inat_rat: drop only iNaturalist rodents (keeps the Korean non-target species: cat, sparrow, pigeon, chipmunk).
iNaturalist rows are the ones whose group does not start with "nz_".
"""
import csv
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "data/processed_synth"
RULES = {
    "no_inat": lambda r: r["group"].startswith("nz_"),
    "no_inat_rat": lambda r: r["group"].startswith("nz_") or r["label"] != "target_rodent",
}

name = sys.argv[1]
keep = RULES[name]
out = ROOT / f"data/processed_synth_{name}"
out.mkdir(exist_ok=True)
with (SRC / "manifest.csv").open(encoding="utf-8-sig", newline="") as f:
    reader = csv.DictReader(f)
    fields, rows = reader.fieldnames, [r for r in reader if keep(r)]
with (out / "manifest.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
meta = json.loads((SRC / "dataset.json").read_text(encoding="utf-8"))
counts = {}
for r in rows:
    counts.setdefault(r["split"], Counter())[r["label"]] += 1
meta.update(counts={s: dict(v) for s, v in counts.items()}, variant=name)
(out / "dataset.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
print(name, json.dumps(meta["counts"]))
