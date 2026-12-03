"""Real trap photos (11-30) through the board pipeline (11-30 crop) and each run's INT8 model.

    .venv\\Scripts\\python.exe tools/experiments/eval_trap02.py <trap_20261130 dir> runs/A runs/B ...
toy_rat/*: the toy rat on the real trap, baseline = the background of the same angle (angle2 -> bg2, final -> bg4).
Empty checks: every background against itself (another noise draw) and the final-angle backgrounds bg5/bg6
against bg4 (same angle, different scene outside the mesh). Decision: target score >= 0.5.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from board_crop import find_change  # noqa: E402
from synth_trap import model_input, rgb565, scores_int8, tf, thumbnail  # noqa: E402

TRAP = Path(sys.argv[1])
RUNS = [Path(p) for p in sys.argv[2:]]
BASE_OF = {"angle2": "bg2", "final": "bg4"}


def frame(path, noise=0.0, seed=0):
    rgb = np.asarray(Image.open(path).convert("RGB")).astype(np.float32)
    if noise:
        rgb = rgb + np.random.default_rng(seed).normal(0, noise, rgb.shape)
    return rgb565(np.clip(np.rint(rgb), 0, 255).astype(np.uint8))


def main():
    bgs = {p.name.split("_")[0]: p for p in sorted((TRAP / "backgrounds").glob("bg*.jpg"))}
    its = []
    for run in RUNS:
        it = tf.lite.Interpreter(model_content=(run / "model_int8.tflite").read_bytes())
        it.allocate_tensors()
        its.append(it)
    print(f"{'toy rat photo':38s} {'crop (x,y,side)':16s}" + "".join(f"{r.name[-18:]:>20s}" for r in RUNS))
    hits = [0] * len(RUNS)
    toys = sorted((TRAP / "toy_rat").glob("*.jpg"))
    for p in toys:
        base = thumbnail(frame(bgs[BASE_OF[p.name.split("_")[0]]]))
        rgb = frame(p)
        roi = find_change(thumbnail(rgb), base)
        if roi is None:
            print(f"{p.name:38s} empty")
            continue
        g = model_input(rgb, *roi)
        scores = [float(scores_int8(it, np.repeat(g[..., None], 3, -1))[0]) for it in its]
        for k, s in enumerate(scores):
            hits[k] += s >= 0.5
        print(f"{p.name:38s} {str(roi):16s}" + "".join(f"{s:>20.2f}" for s in scores))
    print(f"{'rat (score >= 0.5)':55s}" + "".join(f"{f'{h}/{len(toys)}':>20s}" for h in hits))
    for name, path in bgs.items():
        roi = find_change(thumbnail(frame(path, 2.0, 1)), thumbnail(frame(path, 2.0, 2)))
        print(f"empty {name} vs itself (noise 2): {'empty' if roi is None else f'NOT empty {roi}'}")
    for name in ("bg5", "bg6"):
        if name in bgs:
            roi = find_change(thumbnail(frame(bgs[name])), thumbnail(frame(bgs["bg4"])))
            print(f"empty {name} vs bg4 baseline (outside scene differs): {'empty' if roi is None else f'NOT empty {roi}'}")


main()
