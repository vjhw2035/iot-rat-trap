"""Run a training script on the GPU (WSL2) with a VRAM cap, so a game can share the card.

    ~/tfgpu/bin/python tools/gpu_run.py [--vram-mb 3500] scripts/train_teacher.py --data ... --output ...
Native Windows TensorFlow >= 2.11 has no GPU support; this runs inside WSL2 Ubuntu (tensorflow[and-cuda]).
"""
import runpy
import sys

import tensorflow as tf

args = sys.argv[1:]
vram = 3500
if args[:1] == ["--vram-mb"]:
    vram, args = int(args[1]), args[2:]
for gpu in tf.config.list_physical_devices("GPU"):
    tf.config.set_logical_device_configuration(gpu, [tf.config.LogicalDeviceConfiguration(memory_limit=vram)])
# Do not list logical devices here: that initializes TensorFlow, and train.py still sets its thread pools.
print("GPU:", tf.config.list_physical_devices("GPU"), f"cap {vram} MB", flush=True)
sys.argv = args
sys.path.insert(0, str(__import__("pathlib").Path(args[0]).resolve().parent))  # like "python script.py"
runpy.run_path(args[0], run_name="__main__")
