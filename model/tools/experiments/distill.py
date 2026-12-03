"""Knowledge distillation: big gray teacher (EfficientNetB0@224) -> Nano student (MobileNetV1 a0.25@128).
Stage 'teacher' trains and saves teacher + its soft predictions on train/val; stage 'student' distills."""
import os, sys, json
os.environ.setdefault("TF_USE_LEGACY_KERAS", "1"); os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "scripts"))  # model project root
import numpy as np, tensorflow as tf
from common import load_image, load_manifest, read_config
from train import ensure_weights, scores_int8
OUT = ROOT / "runs/distill"; OUT.mkdir(parents=True, exist_ok=True)
base = read_config(); rows = load_manifest(ROOT / "data/processed", base)
tf.random.set_seed(42); np.random.seed(42)
def arrays(split, size):
    r = [x for x in rows if x["split"] == split]; cfg = dict(base, image_size=size)
    return np.stack([load_image(x["absolute_path"], cfg).astype(np.uint8) for x in r]), np.array([base["class_names"].index(x["label"]) for x in r]), r
def aug(x, y):
    x = tf.cast(x, tf.float32); x = tf.image.random_flip_left_right(x)
    return tf.clip_by_value(tf.image.random_brightness(x, 25.5), 0, 255), y
def cbs(): return [tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=10, restore_best_weights=True),
                   tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.3, patience=3, min_lr=1e-6)]
def freeze_bn(m):
    for l in m.layers:
        if isinstance(l, tf.keras.layers.BatchNormalization): l.trainable = False

if sys.argv[1] == "teacher":
    xt, yt, _ = arrays("train", 224); xv, yv, _ = arrays("val", 224)
    bb = tf.keras.applications.EfficientNetB0(input_shape=(224, 224, 3), include_top=False, weights="imagenet")  # expects 0..255
    bb.trainable = False
    inp = tf.keras.Input((224, 224, 3)); h = tf.keras.layers.GlobalAveragePooling2D()(bb(inp, training=False))
    model = tf.keras.Model(inp, tf.keras.layers.Dense(2, activation="softmax")(tf.keras.layers.Dropout(0.3)(h)))
    ds = tf.data.Dataset.from_tensor_slices((xt, yt)).shuffle(len(xt), seed=42).map(aug).batch(16)
    model.compile(tf.keras.optimizers.Adam(1e-3), "sparse_categorical_crossentropy", ["accuracy"])
    model.fit(ds, validation_data=(xv.astype(np.float32), yv), epochs=15, callbacks=cbs(), verbose=2)
    bb.trainable = True; freeze_bn(bb)
    model.compile(tf.keras.optimizers.Adam(5e-5), "sparse_categorical_crossentropy", ["accuracy"])
    model.fit(ds, validation_data=(xv.astype(np.float32), yv), epochs=40, callbacks=cbs(), verbose=2)
    model.save_weights(str(OUT / "teacher.weights.h5"))
    pt = model.predict(xt.astype(np.float32), batch_size=32, verbose=0); pv = model.predict(xv.astype(np.float32), batch_size=32, verbose=0)
    np.save(OUT / "teacher_train_probs.npy", pt); np.save(OUT / "teacher_val_probs.npy", pv)
    print(json.dumps({"teacher_train_acc": float((pt.argmax(1) == yt).mean()), "teacher_val_acc": float((pv.argmax(1) == yv).mean())}))

if sys.argv[1] == "student":
    T, A = float(sys.argv[2]), float(sys.argv[3])   # temperature, weight of hard-label loss
    xt, yt, _ = arrays("train", 128); xv, yv, rv = arrays("val", 128)
    pt = np.load(OUT / "teacher_train_probs.npy")
    soft = tf.nn.softmax(np.log(np.clip(pt, 1e-7, 1)) / T).numpy()
    target = np.concatenate([np.eye(2)[yt], soft], 1).astype(np.float32)
    def loss(y, logits):
        hard = tf.keras.losses.categorical_crossentropy(y[:, :2], tf.nn.softmax(logits))
        kd = tf.keras.losses.kl_divergence(y[:, 2:], tf.nn.softmax(logits / T)) * T * T
        return A * hard + (1 - A) * kd
    bb = tf.keras.applications.MobileNet(input_shape=(128, 128, 3), alpha=0.25, include_top=False, weights=str(ensure_weights(base)))
    bb.trainable = False
    inp = tf.keras.Input((128, 128, 3)); h = tf.keras.layers.Rescaling(1 / 127.5, offset=-1)(inp)
    h = tf.keras.layers.GlobalAveragePooling2D()(bb(h, training=False))
    logits_model = tf.keras.Model(inp, tf.keras.layers.Dense(2)(tf.keras.layers.Dropout(0.1)(h)))
    ds = tf.data.Dataset.from_tensor_slices((xt, target)).shuffle(len(xt), seed=42).map(aug).batch(16)
    vt = np.concatenate([np.eye(2)[yv], np.eye(2)[yv]], 1).astype(np.float32)
    acc = lambda y, l: tf.keras.metrics.categorical_accuracy(y[:, :2], l)
    logits_model.compile(tf.keras.optimizers.Adam(1e-3), loss, [acc])
    logits_model.fit(ds, validation_data=(xv.astype(np.float32), vt), epochs=20, callbacks=cbs(), verbose=0)
    bb.trainable = True; freeze_bn(bb)
    logits_model.compile(tf.keras.optimizers.Adam(1e-4), loss, [acc])
    logits_model.fit(ds, validation_data=(xv.astype(np.float32), vt), epochs=80, callbacks=cbs(), verbose=0)
    model = tf.keras.Model(logits_model.input, tf.keras.layers.Softmax()(logits_model.output))
    pf = model.predict(xv.astype(np.float32), verbose=0)
    conv = tf.lite.TFLiteConverter.from_keras_model(model); conv.optimizations = [tf.lite.Optimize.DEFAULT]
    rep = xt[np.random.default_rng(0).choice(len(xt), 200, replace=False)].astype(np.float32)
    conv.representative_dataset = lambda: ([r[None]] for r in rep)
    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]; conv.inference_input_type = conv.inference_output_type = tf.int8
    tfl = conv.convert(); it = tf.lite.Interpreter(model_content=tfl); it.allocate_tensors()
    pq = np.array([scores_int8(it, x.astype(np.float32)) for x in xv])
    inat = np.array([not r["group"].startswith("nz_") for r in rv])
    res = {"T": T, "A": A, "val_float": round(float((pf.argmax(1) == yv).mean()), 3), "val_int8": round(float((pq.argmax(1) == yv).mean()), 3),
           "int8_missed": round(float((pq.argmax(1)[yv == 0] != 0).mean()), 3), "int8_false_capture": round(float((pq.argmax(1)[yv == 1] == 0).mean()), 3),
           "inat_rodent_int8": round(float((pq.argmax(1)[inat & (yv == 0)] == 0).mean()), 2), "nz_int8": round(float((pq.argmax(1)[~inat] == yv[~inat]).mean()), 3)}
    print(json.dumps(res), flush=True)
    (OUT / f"student_T{T}_A{A}.tflite").write_bytes(tfl); logits_model.save_weights(str(OUT / f"student_T{T}_A{A}.weights.h5"))
