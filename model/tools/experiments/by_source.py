"""Validation (or: <run> test) INT8 accuracy split by data source (iNat vs NZ) and species; lists misclassified files."""
import sys
from collections import defaultdict
from pathlib import Path
run = Path(sys.argv[1]); sys.path.insert(0, str(run.parents[1] / "scripts"))
from common import load_image, load_manifest, read_config
from train import scores_int8, tf
import numpy as np
config = read_config(run / "config.json"); classes = config["class_names"]
rows = [r for r in load_manifest(run, config) if r["split"] == (sys.argv[2] if len(sys.argv) > 2 else "val")]
it = tf.lite.Interpreter(model_content=(run / "model_int8.tflite").read_bytes()); it.allocate_tensors()
stat = defaultdict(lambda: [0, 0]); wrong = []
for r in rows:
    pred = classes[int(np.argmax(scores_int8(it, load_image(r["absolute_path"], config))))]
    src = "NZ" if r["group"].startswith("nz_") else "iNat"
    sp = Path(r["path"]).stem.split("_")[0] if src == "NZ" else "iNat"
    for key in (f"{src} {r['label']}", f"{src} {r['label']} {sp}" if src == "NZ" else None):
        if key: stat[key][0] += pred == r["label"]; stat[key][1] += 1
    if pred != r["label"]: wrong.append(f"{r['label']} -> {pred}: {r['path']}")
for k in sorted(stat): print(f"{k:40s} {stat[k][0]}/{stat[k][1]} = {stat[k][0]/stat[k][1]:.0%}")
print("\n".join(wrong))
