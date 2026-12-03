"""Accuracy (rat recall / non-target correct) of several runs on the shared evaluation sets, INT8."""
import csv
import sys
from pathlib import Path

M = Path(r"C:\Users\vjhw2\OneDrive\문서\ChatGPT\IoT")
sys.path.insert(0, str(M / "scripts"))
from common import load_image, read_config  # noqa: E402
from train import scores_int8, tf  # noqa: E402

config = read_config()


def rows(manifest, base, keep):
    with open(manifest, encoding="utf-8-sig", newline="") as f:
        return [(str(base / r["path"]), r["label"], r["group"]) for r in csv.DictReader(f) if keep(r)]


nat = M / "data/processed/manifest.csv"
sets = {
    "자연 검증": rows(nat, M / "data/raw", lambda r: r["split"] == "val"),
    "자연 시험": rows(nat, M / "data/raw", lambda r: r["split"] == "test"),
    "트랩 합성 검증 (옛 철망 배경, synth-01용)": rows(M / "data/processed_synth/manifest.csv", M / "data",
                                    lambda r: r["split"] == "val" and r["path"].startswith("synth/")),
    "트랩 합성 검증 (실제 트랩 배경, synth-02용)": rows(M / "data/processed_synth02/manifest.csv", M / "data",
                                     lambda r: r["split"] == "val" and r["path"].startswith("synth02/")),
}
images = {k: [load_image(p, config) for p, _, _ in v] for k, v in sets.items()}
for run in sys.argv[1:]:
    it = tf.lite.Interpreter(model_content=(M / run / "model_int8.tflite").read_bytes())
    it.allocate_tensors()
    print(f"== {run}")
    for name, rs in sets.items():
        c = {"target_rodent": [0, 0], "non_target": [0, 0]}
        for (p, lab, g), img in zip(rs, images[name]):
            pred = "target_rodent" if scores_int8(it, img)[0] >= 0.5 else "non_target"
            c[lab][0] += pred == lab
            c[lab][1] += 1
        ok = c["target_rodent"][0] + c["non_target"][0]
        n = c["target_rodent"][1] + c["non_target"][1]
        print(f"  {name} {n}장: {ok / n:.1%} (쥐 {c['target_rodent'][0] / c['target_rodent'][1]:.1%} / "
              f"비대상 {c['non_target'][0] / c['non_target'][1]:.1%})")
