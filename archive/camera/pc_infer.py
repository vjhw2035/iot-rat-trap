"""Run the board's INT8 model on the PC, same quantization as the firmware ('I' command).

The model is read straight from camera_capture/model_data.cpp, so it is always the one on the board.
Works on the Intel Mac with TensorFlow 2.16.2 (interpreter only; training still needs the desktop):
    python3.12 -m venv ~/.venvs/tflite && ~/.venvs/tflite/bin/pip install "tensorflow==2.16.2" "Pillow>=10,<13"
Usage:
    ~/.venvs/tflite/bin/python pc_infer.py photos/.../capture_X.gray [more .gray/.png ...]
    ~/.venvs/tflite/bin/python pc_infer.py --crop L T R B photos/.../capture_X.gray   (box in 128px image coords)
Measured 2026-11-26: same class as the board on 4/4 photos, score difference up to 0.06 (TF 2.16 vs TFLite Micro kernels).
"""
import argparse
import re
from pathlib import Path

import numpy as np
from PIL import Image

MODEL_CPP = Path(__file__).resolve().parent / "camera_capture" / "model_data.cpp"
_interp = None


def model_bytes(path=MODEL_CPP):
    text = path.read_text()
    body = text[text.index("{") + 1:text.rindex("}")]
    return bytes(int(h, 16) for h in re.findall(r"0x[0-9a-fA-F]{2}", body))


def interpreter():
    global _interp
    if _interp is None:
        import tensorflow as tf
        _interp = tf.lite.Interpreter(model_content=model_bytes())
        _interp.allocate_tensors()
    return _interp


def score(gray128: np.ndarray):
    """gray128: uint8 (128,128). Returns (target_rodent, non_target)."""
    it = interpreter()
    inp, out = it.get_input_details()[0], it.get_output_details()[0]
    s, z = inp["quantization"]
    x = gray128.astype(np.float32) / 127.5 - 1.0
    q = np.clip(np.rint(x / s) + z, -128, 127).astype(np.int8)  # np.rint = round-half-even like lrintf
    it.set_tensor(inp["index"], q.reshape(inp["shape"]))
    it.invoke()
    o = it.get_tensor(out["index"]).astype(np.float32).ravel()
    os_, oz = out["quantization"]
    p = (o - oz) * os_ if os_ else o
    return float(p[0]), float(p[1])


def load(path):
    path = Path(path)
    if path.suffix == ".gray":
        return np.frombuffer(path.read_bytes(), np.uint8).reshape(128, 128)
    return np.asarray(Image.open(path).convert("L").resize((128, 128), Image.BOX))


def crop_to_128(gray, box):
    """box = (left, top, right, bottom); made square around its centre, BOX-resized to 128."""
    l, t, r, b = box
    side = max(r - l, b - t)
    cx, cy = (l + r) / 2, (t + b) / 2
    l, t = int(round(cx - side / 2)), int(round(cy - side / 2))
    img = Image.fromarray(gray).crop((l, t, l + side, t + side)).resize((128, 128), Image.BOX)
    return np.asarray(img)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("images", nargs="+")
    parser.add_argument("--crop", nargs=4, type=int, metavar=("L", "T", "R", "B"))
    args = parser.parse_args(argv)
    for f in args.images:
        g = load(f)
        if args.crop:
            g = crop_to_128(g, args.crop)
        t, n = score(g)
        print(f"{Path(f).name}: {'target_rodent' if t >= 0.5 else 'non_target'} "
              f"(target_rodent {t:.3f} / non_target {n:.3f})")


if __name__ == "__main__":
    main()
