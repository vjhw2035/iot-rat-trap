"""INT8 accuracy of several runs on the same sets, split by source (NZ night IR / iNat daytime) and class.

    .venv\\Scripts\\python.exe tools/experiments/compare_runs.py runs/a025-128-kd-01 runs/a025-128-synth-01 ...
Sets: natural val / natural test (data/processed) and the trap-background composites of the val split
(data/processed_synth, paths synth/...). Last block: iNat non-target species (val + test, natural photos),
i.e. how often the Korean non-targets (cat, sparrow, pigeon, chipmunk) are held as rats.
The trap compositing test on the test split is synth_trap.py (pass the run as 4th argument).
"""
import csv
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
from common import load_image, read_config  # noqa: E402
from train import scores_int8, tf  # noqa: E402

REVIEW = Path(r"D:\study\2026_2_final_exam\IoT\project\photo_review\IoT_photo_review.csv")


def rows(manifest, base, keep):
    with open(manifest, encoding="utf-8-sig", newline="") as f:
        return [dict(r, absolute_path=str(base / r["path"])) for r in csv.DictReader(f) if keep(r)]


def inat_species():
    with open(REVIEW, encoding="utf-8-sig", newline="") as f:
        return {Path(r["path"]).stem: r["species"] for r in csv.DictReader(f)}


def main():
    config = read_config()
    classes = config["class_names"]
    species = inat_species()
    natural = ROOT / "data/processed/manifest.csv"
    sets = {
        "natural val": rows(natural, ROOT / "data/raw", lambda r: r["split"] == "val"),
        "natural test": rows(natural, ROOT / "data/raw", lambda r: r["split"] == "test"),
        "trap synth val": rows(ROOT / "data/processed_synth/manifest.csv", ROOT / "data",
                               lambda r: r["split"] == "val" and r["path"].startswith("synth/")),
    }
    synth02 = ROOT / "data/processed_synth02/manifest.csv"  # 11-30: real trap backgrounds (RETRAIN_SYNTH02.md)
    if synth02.exists():
        sets["trap synth02 val"] = rows(synth02, ROOT / "data", lambda r: r["split"] == "val" and r["path"].startswith("synth02/"))
    images = {name: [load_image(r["absolute_path"], config) for r in rs] for name, rs in sets.items()}
    results = {}
    for run in map(Path, sys.argv[1:]):
        it = tf.lite.Interpreter(model_content=(run / "model_int8.tflite").read_bytes())
        it.allocate_tensors()
        stat = defaultdict(lambda: [0, 0])
        for name, rs in sets.items():
            for r, img in zip(rs, images[name]):
                ok = classes[int(np.argmax(scores_int8(it, img)))] == r["label"]
                src = "NZ" if r["group"].startswith("nz_") else "iNat"
                keys = [f"{name} | all", f"{name} | {src} {r['label']}"]
                if src == "iNat" and r["label"] == "non_target" and name.startswith("natural"):
                    keys.append(f"iNat non_target species | {species.get(Path(r['path']).stem, '?')}")
                for k in keys:
                    stat[k][0] += ok
                    stat[k][1] += 1
        results[run.name] = stat
    names = list(results)
    keys = sorted({k for s in results.values() for k in s}, key=lambda k: (k.split(" | ")[0], k))
    print(f"{'set | group':52s}" + "".join(f"{n[-22:]:>24s}" for n in names))
    for k in keys:
        cells = "".join(f"{results[n][k][0] / results[n][k][1]:>17.1%} ({results[n][k][1]:3d})" if results[n][k][1] else f"{'-':>24s}"
                        for n in names)
        print(f"{k:52s}{cells}")


main()
