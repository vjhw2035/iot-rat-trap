"""Train a pretrained MobileNetV1 (alpha 0.25, 128x128) head, optionally fine-tune, and export full INT8."""
import os
os.environ.setdefault("TF_USE_LEGACY_KERAS", "1")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import argparse
import csv
import hashlib
import random
import shutil
import urllib.request
from datetime import datetime
from pathlib import Path

import numpy as np
import tensorflow as tf

from common import RESIZE, ROOT, load_image, load_manifest, read_config, save_json


def ensure_weights(config):
    path = ROOT / "models/pretrained/mobilenet_v1_0.25_128_no_top.h5"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".download")
        try:
            with urllib.request.urlopen(config["pretrained_url"], timeout=60) as response:
                with temporary.open("wb") as stream:
                    shutil.copyfileobj(response, stream)
            if hashlib.sha256(temporary.read_bytes()).hexdigest() != config["pretrained_sha256"]:
                raise ValueError("Downloaded pretrained checkpoint failed SHA-256 verification.")
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)
    if hashlib.sha256(path.read_bytes()).hexdigest() != config["pretrained_sha256"]:
        raise ValueError("Pretrained checkpoint changed; refusing random or unverified initialization.")
    return path


def build_model(config):
    # Keras ImageNet MobileNetV1 alpha=0.25 at 128x128, no top; SHA-256 verified file.
    # Chosen 2026-11-25: alpha=0.1 underfit (train ~71%), this fits Nano flash/RAM estimates.
    size = config["image_size"]
    backbone = tf.keras.applications.MobileNet(input_shape=(size, size, 3), alpha=config["alpha"],
                                               include_top=False, weights=str(ensure_weights(config)))
    backbone.trainable = False
    inputs = tf.keras.Input(shape=(size, size, 3), name="rgb_pixels")
    normalized = tf.keras.layers.Rescaling(1 / 127.5, offset=-1, name="normalize")(inputs)
    # Keep BatchNorm statistics frozen, including during convolutional fine-tuning.
    features = backbone(normalized, training=False)
    pooled = tf.keras.layers.GlobalAveragePooling2D(name="global_pool")(features)
    pooled = tf.keras.layers.Dropout(0.1)(pooled)
    outputs = tf.keras.layers.Dense(len(config["class_names"]), activation="softmax",
                                     name="class_scores")(pooled)
    return tf.keras.Model(inputs, outputs, name="trap_classifier"), backbone


def make_dataset(rows, config, batch_size, training=False, soft=None):
    """soft: per-row teacher probabilities at temperature T (distillation); targets become [one-hot, soft]."""
    labels = {label: i for i, label in enumerate(config["class_names"])}
    paths = [row["absolute_path"] for row in rows]
    ids = [labels[row["label"]] for row in rows]
    if soft is not None:
        ids = np.concatenate([np.eye(len(labels))[ids], soft], axis=1).astype(np.float32)
    dataset = tf.data.Dataset.from_tensor_slices((paths, ids))
    if training:
        dataset = dataset.shuffle(len(rows), seed=config["seed"], reshuffle_each_iteration=True)

    def decode(path, label):
        def read(value):
            return load_image(value.numpy().decode("utf-8"), config)
        image = tf.py_function(read, [path], tf.float32)
        image.set_shape((config["image_size"], config["image_size"], 3))
        if training:
            image = tf.image.random_flip_left_right(image)
            image = tf.image.random_brightness(image, max_delta=25.5)
            image = tf.clip_by_value(image, 0, 255)
        return image, label

    options = tf.data.Options()
    options.threading.private_threadpool_size = 2
    return dataset.map(decode, num_parallel_calls=1).batch(batch_size).with_options(options).prefetch(1)


def load_teacher(teacher_dir, data_dir, rows, temperature):
    """Teacher probabilities for the training rows, softened at the temperature; same split required."""
    if (teacher_dir / "manifest.csv").read_bytes() != (data_dir / "manifest.csv").read_bytes():
        raise ValueError("Teacher was trained on a different data split. Retrain the teacher.")
    with (teacher_dir / "teacher_train_probs.csv").open(encoding="utf-8", newline="") as stream:
        probs = {r["path"]: [float(v) for k, v in r.items() if k != "path"] for r in csv.DictReader(stream)}
    missing = [row["path"] for row in rows if row["path"] not in probs]
    if missing:
        raise ValueError(f"Teacher has no prediction for {len(missing)} training images.")
    logits = np.log(np.clip(np.array([probs[row["path"]] for row in rows]), 1e-7, 1)) / temperature
    return tf.nn.softmax(logits).numpy()


def distillation_loss(temperature, hard_weight, classes):
    """hard_weight * CE(label) + (1 - hard_weight) * T^2 * KL(teacher_T || student_T)."""
    def loss(target, probs):
        hard = tf.keras.losses.categorical_crossentropy(target[:, :classes], probs)
        student = tf.nn.softmax(tf.math.log(tf.clip_by_value(probs, 1e-7, 1.0)) / temperature)
        soft = tf.keras.losses.kl_divergence(target[:, classes:], student) * temperature ** 2
        return hard_weight * hard + (1 - hard_weight) * soft
    return loss


def scores_int8(interpreter, image):
    input_info, output_info = interpreter.get_input_details()[0], interpreter.get_output_details()[0]
    scale, zero = input_info["quantization"]
    if scale < 0.5:  # deploy graph without the Rescaling layer expects pixel / 127.5 - 1
        image = image / 127.5 - 1
    if input_info["shape"][-1] == 1:  # gray deploy graph: the 3 channels are identical
        image = image[..., :1]
    limits = np.iinfo(input_info["dtype"])
    quantized = np.clip(np.rint(image / scale + zero), limits.min, limits.max).astype(input_info["dtype"])
    interpreter.set_tensor(input_info["index"], quantized[None])
    interpreter.invoke()
    output = interpreter.get_tensor(output_info["index"])[0]
    scale, zero = output_info["quantization"]
    return (output.astype(np.float32) - zero) * scale


def evaluate_rows(rows, config, predict):
    classes = config["class_names"]
    confusion = np.zeros((len(classes), len(classes)), dtype=int)
    for row in rows:
        prediction = int(np.argmax(predict(load_image(row["absolute_path"], config))))
        confusion[classes.index(row["label"]), prediction] += 1
    metrics = {}
    for i, label in enumerate(classes):
        true_positive = int(confusion[i, i])
        metrics[label] = {"support": int(confusion[i].sum()),
            "precision": true_positive / int(confusion[:, i].sum()) if confusion[:, i].sum() else 0.0,
            "recall": true_positive / int(confusion[i].sum()) if confusion[i].sum() else 0.0}
    target = classes.index("target_rodent")
    non_target_total = int(confusion.sum() - confusion[target].sum())
    false_capture = int(confusion[:, target].sum() - confusion[target, target])
    return {"count": len(rows), "accuracy": float(np.trace(confusion) / confusion.sum()),
        "class_names": classes, "confusion_rows_actual_columns_predicted": confusion.tolist(),
        "per_class": metrics, "non_target_predicted_as_target_count": false_capture,
        "non_target_predicted_as_target_rate": false_capture / non_target_total if non_target_total else 0.0,
        "target_missed_rate": float(1 - confusion[target, target] / confusion[target].sum()) if confusion[target].sum() else 0.0,
        "note": "Argmax classification only; scores are not calibrated probabilities or actuator commands."}


def deploy_model(model):
    """Integer-deployment graph with the same math, sized for the Nano (BLE + camera + arena in 256 KB):
    1) no leading Rescaling layer: the input is pixel / 127.5 - 1, applied while quantizing the input;
    2) one gray channel instead of the gray copied to 3 channels: conv1's kernel is summed over its
       input channels, which is exact because all three channels are identical. Input tensor 48 -> 16 KB."""
    backbone = model.get_layer(index=[layer.name for layer in model.layers].index("normalize") + 1)
    conv1 = backbone.get_layer("conv1")
    folded = tf.keras.layers.Conv2D(conv1.filters, conv1.kernel_size, strides=conv1.strides, padding=conv1.padding,
                                    use_bias=conv1.use_bias, name="conv1_gray")
    inputs = tf.keras.Input(shape=model.input_shape[1:3] + (1,), name="normalized_gray")
    hidden = folded(inputs)
    folded.set_weights([conv1.get_weights()[0].sum(axis=2, keepdims=True), *conv1.get_weights()[1:]])
    names = [layer.name for layer in backbone.layers]
    for layer in backbone.layers[names.index("conv1") + 1:]:  # MobileNetV1 is a plain chain
        hidden = layer(hidden)
    for layer in model.layers[[l.name for l in model.layers].index(backbone.name) + 1:]:
        hidden = layer(hidden)
    return tf.keras.Model(inputs, hidden, name="trap_classifier_deploy")


def export_int8(model, train_rows, val_rows, config, output, synthetic_only=False):
    rng = np.random.default_rng(config["seed"])
    # Calibration comes from training only and includes every class.
    representatives = []
    for label in config["class_names"]:
        candidates = [row for row in train_rows if row["label"] == label]
        order = rng.permutation(len(candidates))[:100]
        representatives.extend(candidates[int(index)] for index in order)

    def representative_dataset():
        for row in representatives:
            yield [load_image(row["absolute_path"], config)[None, ..., :1] / 127.5 - 1]

    converter = tf.lite.TFLiteConverter.from_keras_model(deploy_model(model))
    converter.optimizations = [tf.lite.Optimize.DEFAULT]
    converter.representative_dataset = representative_dataset
    converter.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]
    converter.inference_input_type = tf.int8
    converter.inference_output_type = tf.int8
    payload = converter.convert()
    (output / "model_int8.tflite").write_bytes(payload)
    interpreter = tf.lite.Interpreter(model_content=payload)
    interpreter.allocate_tensors()
    input_info, output_info = interpreter.get_input_details()[0], interpreter.get_output_details()[0]
    floats = [tensor["name"] for tensor in interpreter.get_tensor_details()
              if tensor["dtype"] in (np.float16, np.float32, np.float64)]
    if floats or input_info["dtype"] != np.int8 or output_info["dtype"] != np.int8:
        raise ValueError(f"Expected integer-only model; floating tensors: {floats}")
    manifest = {"class_names": config["class_names"], "input_shape": input_info["shape"].tolist(),
        "input_dtype": "int8", "input_scale": float(input_info["quantization"][0]),
        "input_zero_point": int(input_info["quantization"][1]),
        "output_dtype": "int8", "output_scale": float(output_info["quantization"][0]),
        "output_zero_point": int(output_info["quantization"][1]),
        "model_size_bytes": len(payload), "model_sha256": hashlib.sha256(payload).hexdigest(),
        "synthetic_only": synthetic_only, "actuation_enabled": False,
        "preprocessing": {"orientation": "EXIF transpose", "channels": "Keras model: gray copied to 3 channels; INT8 deploy model: 1 gray channel (conv1 folded)", "image_size": config["image_size"],
            "roi": config.get("roi"), "resize": RESIZE,
            "pixel_range": [0, 255], "normalization": "before the int8 model (not in graph): pixel / 127.5 - 1",
            "quantization": "clip(round((pixel / 127.5 - 1) / input_scale + input_zero_point), -128, 127)"},
        "calibration_images": len(representatives),
        "deployment_note": "Desktop allocation is not MCU RAM verification. Measure total camera + BLE + tensor arena on Nano."}
    save_json(output / "model_manifest.json", manifest)
    (output / "labels.txt").write_text("\n".join(config["class_names"]) + "\n", encoding="utf-8")
    header = '#pragma once\nextern const unsigned char g_trap_model[];\nextern const unsigned int g_trap_model_len;\n'
    (output / "model_data.h").write_text(header, encoding="utf-8")
    lines = [", ".join(f"0x{byte:02x}" for byte in payload[i:i + 12]) for i in range(0, len(payload), 12)]
    (output / "model_data.cpp").write_text(
        '#include "model_data.h"\nalignas(16) const unsigned char g_trap_model[] = {\n  '
        + ",\n  ".join(lines) + f'\n}};\nconst unsigned int g_trap_model_len = {len(payload)};\n', encoding="utf-8")
    float_metrics = evaluate_rows(val_rows, config, lambda image: model(image[None], training=False).numpy()[0])
    int8_metrics = evaluate_rows(val_rows, config, lambda image: scores_int8(interpreter, image))
    save_json(output / "validation_metrics.json", {"split": "val", "synthetic_only": synthetic_only,
               "float": float_metrics, "int8": int8_metrics,
               "accuracy_change_int8_minus_float": int8_metrics["accuracy"] - float_metrics["accuracy"]})
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--config", type=Path, default=ROOT / "config.json")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--epochs", type=int, default=20)
    parser.add_argument("--finetune-epochs", type=int, default=0)
    parser.add_argument("--finetune-layers", type=int, default=20, help="Trailing backbone layers to unfreeze (0 = all).")
    parser.add_argument("--finetune-lr", type=float, default=1e-5)
    parser.add_argument("--patience", type=int, default=5, help="Early stopping patience; >5 also lowers LR on plateau.")
    parser.add_argument("--teacher", type=Path, help="train_teacher.py run folder: enables knowledge distillation.")
    parser.add_argument("--kd-temperature", type=float, default=8.0)
    parser.add_argument("--kd-hard-weight", type=float, default=0.3, help="Weight of the true-label loss (rest: teacher).")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--synthetic-only", action="store_true", help="Mark plumbing tests; no biological performance claims.")
    args = parser.parse_args()
    if args.epochs < 1 or args.finetune_epochs < 0 or args.batch_size < 1:
        parser.error("Invalid epoch count or batch size.")
    config = read_config(args.config)
    rows = load_manifest(args.data, config)
    # tf-keras's utility seeds an internal Random.randint(1, 1e9) path that
    # rejects float bounds on Python 3.12. Seed the three public RNGs directly.
    random.seed(config["seed"])
    np.random.seed(config["seed"])
    tf.random.set_seed(config["seed"])
    tf.config.threading.set_inter_op_parallelism_threads(2)
    tf.config.threading.set_intra_op_parallelism_threads(2)
    output = args.output or ROOT / "runs" / datetime.now().strftime("%Y%m%d-%H%M%S")
    output.mkdir(parents=True, exist_ok=False)
    save_json(output / "config.json", config)
    save_json(output / "training_settings.json", {"epochs": args.epochs, "finetune_epochs": args.finetune_epochs,
              "finetune_layers": args.finetune_layers, "finetune_lr": args.finetune_lr, "patience": args.patience,
              "teacher": str(args.teacher) if args.teacher else None, "kd_temperature": args.kd_temperature,
              "kd_hard_weight": args.kd_hard_weight,
              "batch_size": args.batch_size, "synthetic_only": args.synthetic_only, "tensorflow": tf.__version__})
    for name in ("manifest.csv", "dataset.json"):
        shutil.copyfile(args.data / name, output / name)
    train_rows = [row for row in rows if row["split"] == "train"]
    val_rows = [row for row in rows if row["split"] == "val"]
    classes = len(config["class_names"])
    if args.teacher:
        soft = load_teacher(args.teacher, args.data, train_rows, args.kd_temperature)
        train_ds = make_dataset(train_rows, config, args.batch_size, training=True, soft=soft)
        # Validation keeps true labels only (duplicated into the soft slot): no teacher on val.
        val_ds = make_dataset(val_rows, config, args.batch_size,
                              soft=np.eye(classes)[[config["class_names"].index(r["label"]) for r in val_rows]])
        loss = distillation_loss(args.kd_temperature, args.kd_hard_weight, classes)
        metrics = [lambda y, p: tf.keras.metrics.categorical_accuracy(y[:, :classes], p)]
    else:
        train_ds = make_dataset(train_rows, config, args.batch_size, training=True)
        val_ds = make_dataset(val_rows, config, args.batch_size)
        loss, metrics = "sparse_categorical_crossentropy", ["accuracy"]
    model, backbone = build_model(config)
    model.compile(optimizer=tf.keras.optimizers.Adam(1e-3), loss=loss, metrics=metrics)
    checkpoint = tf.keras.callbacks.ModelCheckpoint(str(output / "best.weights.h5"), monitor="val_loss",
                                                      save_best_only=True, save_weights_only=True)
    def callbacks():
        extra = [tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.3, patience=3, min_lr=1e-6)] if args.patience > 5 else []
        return [checkpoint, tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=args.patience, restore_best_weights=True)] + extra
    history = {"head": model.fit(train_ds, validation_data=val_ds, epochs=args.epochs, callbacks=callbacks(), verbose=2).history}
    model.load_weights(str(output / "best.weights.h5"))
    if args.finetune_epochs:
        backbone.trainable = True
        for i, layer in enumerate(backbone.layers):
            first = 0 if args.finetune_layers == 0 else len(backbone.layers) - args.finetune_layers
            layer.trainable = i >= first and not isinstance(layer, tf.keras.layers.BatchNormalization)
        model.compile(optimizer=tf.keras.optimizers.Adam(args.finetune_lr), loss=loss, metrics=metrics)
        history["finetune"] = model.fit(train_ds, validation_data=val_ds, epochs=args.finetune_epochs,
                                         callbacks=callbacks(), verbose=2).history
        model.load_weights(str(output / "best.weights.h5"))
    save_json(output / "history.json", {stage: {k: [float(v) for v in values] for k, values in h.items()} for stage, h in history.items()})
    model.save(str(output / "model.keras"))
    info = export_int8(model, train_rows, val_rows, config, output, args.synthetic_only)
    print(f"Saved {output}; INT8 model {info['model_size_bytes']:,} bytes. Test set was not evaluated.")


if __name__ == "__main__":
    main()
