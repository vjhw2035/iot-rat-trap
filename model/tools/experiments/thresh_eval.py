"""Natural val/test accuracy of one run at several rat-score thresholds (board decides rat if score >= t)."""
import csv
import sys
from pathlib import Path

M = Path(r"C:\Users\vjhw2\OneDrive\문서\ChatGPT\IoT")
sys.path.insert(0, str(M / "scripts"))
from common import load_image, read_config  # noqa: E402
from train import scores_int8, tf  # noqa: E402

config = read_config()
it = tf.lite.Interpreter(model_content=(M / sys.argv[1] / "model_int8.tflite").read_bytes())
it.allocate_tensors()
for split in ("val", "test"):
    rows = [r for r in csv.DictReader(open(M / "data/processed/manifest.csv", encoding="utf-8-sig")) if r["split"] == split]
    scored = [(float(scores_int8(it, load_image(str(M / "data/raw" / r["path"]), config))[0]), r["label"]) for r in rows]
    for t in (0.5, 0.4, 0.3):
        rat = [s >= t for s, l in scored if l == "target_rodent"]
        non = [s < t for s, l in scored if l == "non_target"]
        acc = (sum(rat) + sum(non)) / len(scored)
        print(f"{split} {len(scored)} t={t}: acc {acc:.1%}, rat missed {1 - sum(rat) / len(rat):.1%}, "
              f"non-target as rat {1 - sum(non) / len(non):.1%}")
