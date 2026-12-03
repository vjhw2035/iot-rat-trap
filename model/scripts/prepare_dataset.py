"""Index reviewed photos and split whole capture groups; never move originals."""
import argparse
import csv
import random
from collections import Counter, defaultdict
from pathlib import Path

from common import EXTENSIONS, ROOT, load_image, pixel_digest, preprocessing, read_config, save_json


def assign_splits(rows, config):
    by_group = defaultdict(Counter)
    for row in rows:
        by_group[row["group"]][row["label"]] += 1
    for label in config["class_names"]:
        if sum(label in counts for counts in by_group.values()) < 3:
            raise ValueError(f"{label}: need at least 3 independent groups (train/val/test).")
    groups = sorted(by_group)
    val_fraction, test_fraction = config["validation_fraction"], config["test_fraction"]
    if not (0 < val_fraction < 1 and 0 < test_fraction < 1 and val_fraction + test_fraction < 1):
        raise ValueError("Invalid split fractions.")
    # Small datasets need enough groups to cover every class even when a group
    # contains only one class. Find the minimum cover for these labels.
    labels = config["class_names"]
    cover = {0: 0}
    for counts in by_group.values():
        mask = sum(1 << i for i, label in enumerate(labels) if counts[label])
        for old_mask, cost in list(cover.items()):
            combined = old_mask | mask
            cover[combined] = min(cover.get(combined, len(groups) + 1), cost + 1)
    minimum_groups = cover[(1 << len(labels)) - 1]
    n_val = max(minimum_groups, round(len(groups) * val_fraction))
    n_test = max(minimum_groups, round(len(groups) * test_fraction))
    if n_val + n_test >= len(groups):
        raise ValueError("Too few independent groups.")
    rng, best, best_score = random.Random(config["seed"]), None, float("inf")
    totals = Counter(row["label"] for row in rows)
    desired = {"train": 1 - val_fraction - test_fraction, "val": val_fraction, "test": test_fraction}
    for _ in range(2000):
        rng.shuffle(groups)
        assignment = {group: "val" if i < n_val else "test" if i < n_val + n_test else "train"
                      for i, group in enumerate(groups)}
        counts = defaultdict(Counter)
        for group, split in assignment.items():
            counts[split].update(by_group[group])
        if any(not counts[split][label] for split in desired for label in totals):
            continue
        score = sum(abs(counts[split][label] / totals[label] - ratio)
                    for split, ratio in desired.items() for label in totals)
        if score < best_score:
            best, best_score = assignment.copy(), score
    if best is None:
        raise ValueError("Could not split all classes by group. Add independent sessions or adjust fractions.")
    return best


def prepare(source, output, config, force=False):
    source, output = Path(source).resolve(), Path(output).resolve()
    if (output / "manifest.csv").exists() and not force:
        raise ValueError("Manifest exists. Use --force only before starting a new experiment.")
    rows, seen = [], {}
    if not source.is_dir():
        raise ValueError(f"Source folder does not exist: {source}")
    unexpected = [p.name for p in source.iterdir() if p.is_dir() and p.name not in config["class_names"]]
    if unexpected:
        raise ValueError(f"Unknown class directories: {unexpected}")
    for label in config["class_names"]:
        folder = source / label
        for path in sorted(folder.rglob("*")) if folder.exists() else []:
            if path.suffix.lower() not in EXTENSIONS or not path.is_file():
                continue
            relative = path.relative_to(folder)
            if len(relative.parts) < 2:
                raise ValueError(f"Put images inside a session folder: {path}")
            load_image(path, config)  # Validate decode and ROI now, rather than during training.
            digest = pixel_digest(path)
            if digest in seen:
                raise ValueError(f"Duplicate image pixels: {path} and {seen[digest]}")
            seen[digest] = path
            rows.append({"path": path.relative_to(source).as_posix(), "label": label,
                         "group": relative.parts[0], "pixel_sha256": digest})
    if not rows:
        raise ValueError("No reviewed photos found. See README.md for the class/session folder layout.")
    assignment = assign_splits(rows, config)
    for row in rows:
        row["split"] = assignment[row["group"]]
    output.mkdir(parents=True, exist_ok=True)
    with (output / "manifest.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["path", "label", "group", "split", "pixel_sha256"])
        writer.writeheader()
        writer.writerows(rows)
    summary = {split: dict(Counter(row["label"] for row in rows if row["split"] == split))
               for split in ("train", "val", "test")}
    save_json(output / "dataset.json", {"source_root": str(source), "class_names": config["class_names"],
              "preprocessing": preprocessing(config),
              "seed": config["seed"], "counts": summary})
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "data/raw")
    parser.add_argument("--output", type=Path, default=ROOT / "data/processed")
    parser.add_argument("--config", type=Path, default=ROOT / "config.json")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    try:
        print(prepare(args.source, args.output, read_config(args.config), args.force))
    except (ValueError, OSError) as error:
        parser.exit(2, f"Dataset error: {error}\n")


if __name__ == "__main__":
    main()
