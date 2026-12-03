"""Shared image contract: EXIF orientation, optional ROI, center square crop, grayscale copied to 3 channels, 0..255."""
import csv
import hashlib
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
EXTENSIONS = {".jpg", ".jpeg", ".png", ".bmp"}
# Must match camera_capture.ino 'R': center square crop, box-averaged down to 128x128,
# then Pillow "L" luma (R*19595 + G*38470 + B*7471 + 32768) >> 16. IR trap images are monochrome.
RESIZE = "center square crop, Pillow BOX downscale, Pillow L grayscale x3"


def preprocessing(config):
    return {"image_size": config["image_size"], "roi": config.get("roi"), "resize": RESIZE}


def read_config(path=None):
    config = json.loads(Path(path or ROOT / "config.json").read_text(encoding="utf-8"))
    if config["image_size"] != 128 or config["alpha"] != 0.25:
        raise ValueError("This pretrained checkpoint requires 128x128, alpha=0.25 (chosen 2026-11-25 by model comparison).")
    # Empty traps are handled on the board by comparison with a reference frame, not by the model.
    if len(config["class_names"]) != 2 or set(config["class_names"]) != {"target_rodent", "non_target"}:
        raise ValueError("Expected target_rodent and non_target exactly once.")
    return config


def load_image(path, config):
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
        roi = config.get("roi")
        if roi is not None:
            if (len(roi) != 4 or any(type(v) is not int for v in roi)
                    or not (0 <= roi[0] < roi[2] <= image.width
                            and 0 <= roi[1] < roi[3] <= image.height)):
                raise ValueError(f"ROI outside image or not integer [left,top,right,bottom]: {path}")
            image = image.crop(tuple(roi))
        size = config["image_size"]
        image = ImageOps.fit(image, (size, size), method=Image.Resampling.BOX, centering=(0.5, 0.5))
        gray = np.asarray(image.convert("L"), dtype=np.float32)
        return np.repeat(gray[..., None], 3, axis=2)


def pixel_digest(path):
    with Image.open(path) as image:
        image = ImageOps.exif_transpose(image).convert("RGB")
        content = f"{image.width}x{image.height}:".encode() + image.tobytes()
        return hashlib.sha256(content).hexdigest()


def load_manifest(dataset_dir, config):
    dataset_dir = Path(dataset_dir).resolve()
    metadata = json.loads((dataset_dir / "dataset.json").read_text(encoding="utf-8"))
    if metadata["class_names"] != config["class_names"]:
        raise ValueError("Class order changed. Rebuild the dataset manifest.")
    if metadata["preprocessing"] != preprocessing(config):
        raise ValueError("Preprocessing changed. Rebuild the dataset manifest.")
    with (dataset_dir / "manifest.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("Manifest is empty.")
    groups, hashes, counts = {}, {}, {}
    source = Path(metadata["source_root"])
    if not source.is_dir() and (ROOT / "data/raw").is_dir():
        # Moved to another PC (different user/OneDrive path); the per-file pixel hashes
        # checked below still guarantee these are exactly the same images.
        source = ROOT / "data/raw"
    for row in rows:
        if row["label"] not in config["class_names"] or row["split"] not in ("train", "val", "test"):
            raise ValueError("Unknown label or split in manifest.")
        path = (source / row["path"]).resolve()
        if not path.is_relative_to(source) or not path.is_file():
            raise ValueError(f"Missing image or path outside source root: {path}")
        if pixel_digest(path) != row["pixel_sha256"]:
            raise ValueError(f"Image changed after preparation: {path}")
        for mapping, key in ((groups, row["group"]), (hashes, row["pixel_sha256"])):
            if key in mapping and mapping[key] != row["split"]:
                raise ValueError(f"Data leakage across splits: {key}")
            mapping[key] = row["split"]
        row["absolute_path"] = str(path)
        counts[row["split"], row["label"]] = counts.get((row["split"], row["label"]), 0) + 1
    for split in ("train", "val", "test"):
        for label in config["class_names"]:
            if not counts.get((split, label)):
                raise ValueError(f"Missing class in {split}: {label}")
    return rows


def save_json(path, value):
    Path(path).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False),
                          encoding="utf-8")
