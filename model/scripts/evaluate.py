"""Evaluate an exported INT8 model. Test is explicit and never used for tuning."""
import argparse
import json
from pathlib import Path

from common import load_manifest, read_config, save_json
from train import evaluate_rows, scores_int8, tf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    parser.add_argument("--split", choices=["val", "test"], default="val")
    args = parser.parse_args()
    config = read_config(args.run / "config.json")
    rows = [row for row in load_manifest(args.run, config) if row["split"] == args.split]
    metadata = json.loads((args.run / "model_manifest.json").read_text(encoding="utf-8"))
    interpreter = tf.lite.Interpreter(model_content=(args.run / "model_int8.tflite").read_bytes())
    interpreter.allocate_tensors()
    metrics = evaluate_rows(rows, config, lambda image: scores_int8(interpreter, image))
    metrics.update({"split": args.split, "synthetic_only": metadata["synthetic_only"]})
    save_json(args.run / f"{args.split}_int8_metrics.json", metrics)
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
