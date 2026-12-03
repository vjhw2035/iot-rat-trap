"""Re-export an existing run's trained Keras model to INT8 (e.g. after an export-format change)."""
import argparse
import shutil
from pathlib import Path

from common import load_manifest, read_config
from train import export_int8, tf


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    config = read_config(args.run / "config.json")
    rows = load_manifest(args.run, config)
    backup = args.run / "previous_export"
    backup.mkdir(exist_ok=True)
    for name in ("model_int8.tflite", "model_data.cpp", "model_manifest.json", "validation_metrics.json"):
        if (args.run / name).exists():
            shutil.copy2(args.run / name, backup / name)
    model = tf.keras.models.load_model(str(args.run / "model.keras"), compile=False)
    info = export_int8(model, [r for r in rows if r["split"] == "train"], [r for r in rows if r["split"] == "val"],
                       config, args.run)
    print(f"Re-exported {args.run}: {info['model_size_bytes']:,} bytes, input scale {info['input_scale']}, "
          f"zero {info['input_zero_point']}. Previous files in {backup}.")


if __name__ == "__main__":
    main()
