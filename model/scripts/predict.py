"""Print image classification scores; never control or recommend trap actuation."""
import argparse
import json
from pathlib import Path

from common import load_image, read_config
from train import scores_int8, tf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--image", type=Path, required=True)
    args = parser.parse_args()
    config = read_config(args.run / "config.json")
    metadata = json.loads((args.run / "model_manifest.json").read_text(encoding="utf-8"))
    # The native file loader can reject Korean Windows paths. Python handles
    # Unicode paths correctly; pass the bytes to the interpreter instead.
    interpreter = tf.lite.Interpreter(model_content=(args.run / "model_int8.tflite").read_bytes())
    interpreter.allocate_tensors()
    scores = scores_int8(interpreter, load_image(args.image, config))
    print(json.dumps({"label": config["class_names"][int(scores.argmax())],
        "scores": dict(zip(config["class_names"], map(float, scores))),
        "synthetic_only": metadata["synthetic_only"], "actuation_enabled": False}, indent=2))


if __name__ == "__main__":
    main()
