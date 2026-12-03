"""Train a large PC-only teacher (EfficientNetB0, 224x224, same gray preprocessing) for distillation.

The teacher never runs on the Nano. Its class probabilities on the training split are saved for
`train.py --teacher <this run>`; validation/test labels are never given to the student as soft targets.
"""
import os
os.environ.setdefault("TF_USE_LEGACY_KERAS", "1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import argparse
import csv
import hashlib
import random
import shutil
from pathlib import Path

import numpy as np
import tensorflow as tf

from common import ROOT, load_image, load_manifest, read_config, save_json

TEACHER_SIZE = 224


def load_split(rows, config, split):
    picked = [row for row in rows if row["split"] == split]
    teacher_config = dict(config, image_size=TEACHER_SIZE)
    images = np.stack([load_image(row["absolute_path"], teacher_config).astype(np.uint8) for row in picked])
    labels = np.array([config["class_names"].index(row["label"]) for row in picked])
    return picked, images, labels


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=15)
    parser.add_argument("--finetune-epochs", type=int, default=40)
    args = parser.parse_args()
    config = read_config()
    rows = load_manifest(args.data, config)
    random.seed(config["seed"]); np.random.seed(config["seed"]); tf.random.set_seed(config["seed"])
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(args.data / "manifest.csv", args.output / "manifest.csv")
    train_rows, x_train, y_train = load_split(rows, config, "train")
    _, x_val, y_val = load_split(rows, config, "val")

    def augment(image, label):
        image = tf.image.random_flip_left_right(tf.cast(image, tf.float32))
        return tf.clip_by_value(tf.image.random_brightness(image, 25.5), 0, 255), label

    train_ds = (tf.data.Dataset.from_tensor_slices((x_train, y_train))
                .shuffle(len(x_train), seed=config["seed"]).map(augment).batch(16))
    # Kept uint8 and cast per batch (11-27): float32 copies of all images ran out of RAM under WSL (6 GB cap).
    def as_float(x):
        return tf.data.Dataset.from_tensor_slices(x).batch(32).map(lambda b: tf.cast(b, tf.float32))

    val = tf.data.Dataset.from_tensor_slices((x_val, y_val)).batch(32).map(lambda b, y: (tf.cast(b, tf.float32), y))
    # EfficientNet includes its own 0..255 input scaling.
    backbone = tf.keras.applications.EfficientNetB0(input_shape=(TEACHER_SIZE, TEACHER_SIZE, 3),
                                                    include_top=False, weights="imagenet")
    backbone.trainable = False
    inputs = tf.keras.Input((TEACHER_SIZE, TEACHER_SIZE, 3))
    pooled = tf.keras.layers.GlobalAveragePooling2D()(backbone(inputs, training=False))
    outputs = tf.keras.layers.Dense(len(config["class_names"]), activation="softmax")(tf.keras.layers.Dropout(0.3)(pooled))
    model = tf.keras.Model(inputs, outputs, name="teacher")

    def callbacks():
        return [tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=10, restore_best_weights=True),
                tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.3, patience=3, min_lr=1e-6)]

    model.compile(tf.keras.optimizers.Adam(1e-3), "sparse_categorical_crossentropy", ["accuracy"])
    model.fit(train_ds, validation_data=val, epochs=args.epochs, callbacks=callbacks(), verbose=2)
    backbone.trainable = True
    for layer in backbone.layers:  # keep BatchNorm statistics frozen
        if isinstance(layer, tf.keras.layers.BatchNormalization):
            layer.trainable = False
    model.compile(tf.keras.optimizers.Adam(5e-5), "sparse_categorical_crossentropy", ["accuracy"])
    model.fit(train_ds, validation_data=val, epochs=args.finetune_epochs, callbacks=callbacks(), verbose=2)
    model.save_weights(str(args.output / "teacher.weights.h5"))

    train_probs = model.predict(as_float(x_train), verbose=0)
    val_probs = model.predict(as_float(x_val), verbose=0)
    with (args.output / "teacher_train_probs.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["path", *config["class_names"]])
        for row, probs in zip(train_rows, train_probs):
            writer.writerow([row["path"], *(f"{p:.6f}" for p in probs)])
    metrics = {"teacher": "EfficientNetB0", "input_size": TEACHER_SIZE,
               "train_accuracy": float((train_probs.argmax(1) == y_train).mean()),
               "val_accuracy": float((val_probs.argmax(1) == y_val).mean()),
               "manifest_sha256": hashlib.sha256((args.data / "manifest.csv").read_bytes()).hexdigest()}
    save_json(args.output / "teacher_metrics.json", metrics)
    print(metrics)


if __name__ == "__main__":
    main()
