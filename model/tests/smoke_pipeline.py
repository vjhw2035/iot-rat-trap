"""Exercise real pretrained weights, training, fine-tuning and INT8 export on fake pictures.

All generated files are isolated under runs/. No rodent-recognition performance is measured.
"""
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from common import read_config
from prepare_dataset import prepare


def main():
    folder = ROOT / "runs" / ("smoke-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    source = folder / "synthetic-raw"
    config = read_config()
    rng = np.random.default_rng(123)
    for label in config["class_names"]:
        for group in range(9):
            session = source / label / f"synthetic_session_{group}"
            session.mkdir(parents=True)
            Image.fromarray(rng.integers(0, 256, (96, 128, 3), dtype=np.uint8)).save(session / "fake.png")
    data = folder / "dataset"
    prepare(source, data, config)
    output = folder / "model"
    subprocess.run([sys.executable, str(ROOT / "scripts/train.py"), "--data", str(data),
        "--output", str(output), "--epochs", "1", "--finetune-epochs", "1", "--batch-size", "3",
        "--synthetic-only"], check=True)
    info = json.loads((output / "model_manifest.json").read_text(encoding="utf-8"))
    assert info["synthetic_only"] is True and info["actuation_enabled"] is False
    assert info["input_dtype"] == info["output_dtype"] == "int8"
    assert info["input_shape"] == [1, 128, 128, 1]  # deploy graph: 1 gray channel
    assert (output / "model_int8.tflite").stat().st_size == info["model_size_bytes"]
    assert not (output / "test_int8_metrics.json").exists()
    subprocess.run([sys.executable, str(ROOT / "scripts/predict.py"), "--run", str(output),
        "--image", str(source / "non_target/synthetic_session_0/fake.png")], check=True)
    subprocess.run([sys.executable, str(ROOT / "scripts/evaluate.py"), "--run", str(output),
        "--split", "test"], check=True)
    print(f"PASS: synthetic plumbing only. Artifacts: {output}")


if __name__ == "__main__":
    main()
