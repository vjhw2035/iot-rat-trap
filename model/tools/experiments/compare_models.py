"""Compare backbones / input sizes on the same split. Same recipe for all: head 20 ep (1e-3), full fine-tune 40 ep (1e-4), BN frozen."""
import os, sys, json
os.environ.setdefault("TF_USE_LEGACY_KERAS", "1"); os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]; sys.path.insert(0, str(ROOT / "scripts"))  # model project root
import numpy as np, tensorflow as tf
from common import load_image, load_manifest, read_config
from train import ensure_weights, scores_int8
base = read_config(); rows = load_manifest(ROOT / "data/processed", base)
tf.random.set_seed(42); np.random.seed(42)
cache = {}
def arrays(split, size, subset="all"):
    key = (split, size, subset)
    if key not in cache:
        cfg = dict(base, image_size=size); r = [x for x in rows if x["split"] == split and (subset == "all" or not Path(x["path"]).name.startswith("b2_"))]
        cache[key] = (np.stack([load_image(x["absolute_path"], cfg) for x in r]),
                      np.array([base["class_names"].index(x["label"]) for x in r]), r)
    return cache[key]
def backbone_for(name, size):
    if name == "v1_0.1_ei":
        orig = tf.keras.models.load_model(str(ensure_weights(base)), compile=False)
        conf = orig.get_config(); conf["layers"][0]["config"]["batch_input_shape"] = (None, size, size, 3)
        m = tf.keras.Model.from_config(conf); m.set_weights(orig.get_weights())
        return tf.keras.Model(m.input, m.get_layer("conv_pw_13_relu").output)
    if name == "v1_0.25":
        return tf.keras.applications.MobileNet(input_shape=(size, size, 3), alpha=0.25, include_top=False, weights="imagenet")
    if name == "v2_0.35":
        return tf.keras.applications.MobileNetV2(input_shape=(size, size, 3), alpha=0.35, include_top=False, weights="imagenet")
def augment(x, y):
    x = tf.image.random_flip_left_right(x); x = tf.clip_by_value(tf.image.random_brightness(x, 25.5), 0, 255); return x, y
STRONG = tf.keras.Sequential([tf.keras.layers.RandomRotation(0.05, fill_mode="reflect"),
    tf.keras.layers.RandomZoom((-0.25, 0.1), fill_mode="reflect"), tf.keras.layers.RandomTranslation(0.1, 0.1, fill_mode="reflect"),
    tf.keras.layers.RandomContrast(0.3)])
def augment_strong(x, y):
    x, y = augment(x, y)
    x = STRONG(x[None], training=True)[0]
    x = x + tf.random.normal(tf.shape(x[..., :1]), stddev=tf.random.uniform([], 0, 8))  # sensor noise, same on all channels
    return tf.clip_by_value(x, 0, 255), y
def arena_bytes(tfl):
    it = tf.lite.Interpreter(model_content=tfl); it.allocate_tensors()
    det = {t["index"]: t for t in it.get_tensor_details()}; ops = it._get_ops_details()
    produced = {o for op in ops for o in op["outputs"]} | {it.get_input_details()[0]["index"]}
    size = lambda i: int(np.prod(det[i]["shape"])) * np.dtype(det[i]["dtype"]).itemsize
    return max(sum(size(i) for i in list(op["inputs"]) + list(op["outputs"]) if i in produced and i >= 0) for op in ops)
def run(name, size, aug="basic", smooth=0.0, subset="all"):
    xt, yt, _ = arrays("train", size, subset); xv, yv, rv = arrays("val", size)
    bb = backbone_for(name, size); bb.trainable = False
    inp = tf.keras.Input((size, size, 3)); h = tf.keras.layers.Rescaling(1 / 127.5, offset=-1)(inp)
    h = tf.keras.layers.GlobalAveragePooling2D()(bb(h, training=False)); h = tf.keras.layers.Dropout(0.1)(h)
    model = tf.keras.Model(inp, tf.keras.layers.Dense(2, activation="softmax")(h))
    ds = tf.data.Dataset.from_tensor_slices((xt, yt)).shuffle(len(xt), seed=42).map(augment_strong if aug == "strong" else augment).batch(16)
    PAT = int(os.environ.get("PATIENCE", "5"))
    es = lambda: [tf.keras.callbacks.EarlyStopping(monitor="val_loss", patience=PAT, restore_best_weights=True)] + (
        [tf.keras.callbacks.ReduceLROnPlateau(monitor="val_loss", factor=0.3, patience=3, min_lr=1e-6)] if PAT > 5 else [])
    loss = tf.keras.losses.SparseCategoricalCrossentropy() if not smooth else (lambda yt_, yp: tf.keras.losses.categorical_crossentropy(tf.one_hot(tf.cast(tf.reshape(yt_, [-1]), tf.int32), 2), yp, label_smoothing=smooth))
    model.compile(tf.keras.optimizers.Adam(1e-3), loss, ["accuracy"])
    model.fit(ds, validation_data=(xv, yv), epochs=20, callbacks=es(), verbose=0)
    bb.trainable = True
    for l in bb.layers:
        if isinstance(l, tf.keras.layers.BatchNormalization): l.trainable = False
    model.compile(tf.keras.optimizers.Adam(1e-4), loss, ["accuracy"])
    hist = model.fit(ds, validation_data=(xv, yv), epochs=int(os.environ.get("FT_EPOCHS", "40")), callbacks=es(), verbose=0).history
    train_acc = model.evaluate(xt, yt, verbose=0)[1]; float_acc = model.evaluate(xv, yv, verbose=0)[1]
    conv = tf.lite.TFLiteConverter.from_keras_model(model); conv.optimizations = [tf.lite.Optimize.DEFAULT]
    rep = xt[np.random.default_rng(0).choice(len(xt), 200, replace=False)]
    conv.representative_dataset = lambda: ([r[None]] for r in rep)
    conv.target_spec.supported_ops = [tf.lite.OpsSet.TFLITE_BUILTINS_INT8]; conv.inference_input_type = conv.inference_output_type = tf.int8
    tfl = conv.convert(); it = tf.lite.Interpreter(model_content=tfl); it.allocate_tensors()
    pred = np.array([np.argmax(scores_int8(it, x)) for x in xv]); int8_acc = float((pred == yv).mean())
    inat = np.array([not r["group"].startswith("nz_") for r in rv]); rod = yv == 0
    res = {"patience": int(os.environ.get("PATIENCE", "5")), "model": name, "size": size, "aug": aug, "smooth": smooth, "train_subset": subset, "n_train": len(xt), "train_acc": round(train_acc, 3), "val_float": round(float_acc, 3), "val_int8": round(int8_acc, 3),
           "inat_rodent_int8": round(float((pred[inat & rod] == 0).mean()), 2), "nz_int8": round(float((pred[~inat] == yv[~inat]).mean()), 3), "nz_mustelid_int8": round(float(np.mean([pred[i] == yv[i] for i, r in enumerate(rv) if "mustelid" in r["path"]])), 2),
           "flash_kb": round(len(tfl) / 1024), "arena_est_kb": round(arena_bytes(tfl) / 1024), "epochs_ft": len(hist["loss"])}
    print(json.dumps(res), flush=True)
    out = ROOT / "runs/compare"; out.mkdir(parents=True, exist_ok=True); (out / f"{name}_{size}_{aug}_{smooth}_{subset}.tflite").write_bytes(tfl)
for spec in sys.argv[1:]:
    parts = spec.split("@"); run(parts[0], int(parts[1]), parts[2] if len(parts) > 2 else "basic", float(parts[3]) if len(parts) > 3 else 0.0, parts[4] if len(parts) > 4 else "all")
