"""Data leakage checks are part of the training input contract."""
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from common import load_image, load_manifest, read_config
from prepare_dataset import prepare


class DatasetTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.source = self.root / "raw"
        self.config = read_config()
        rng = np.random.default_rng(42)
        # Each session contains every label: the entire session must stay together.
        for label in self.config["class_names"]:
            for group in range(9):
                folder = self.source / label / f"session_{group}"
                folder.mkdir(parents=True)
                Image.fromarray(rng.integers(0, 256, (60, 80, 3), dtype=np.uint8)).save(folder / "image.png")

    def tearDown(self):
        self.temporary.cleanup()

    def test_sessions_and_classes_are_preserved(self):
        output = self.root / "processed"
        prepare(self.source, output, self.config)
        rows = load_manifest(output, self.config)
        self.assertEqual(len(rows), 18)
        for group in {row["group"] for row in rows}:
            self.assertEqual(len({row["split"] for row in rows if row["group"] == group}), 1)
        for split in ("train", "val", "test"):
            self.assertEqual({row["label"] for row in rows if row["split"] == split}, set(self.config["class_names"]))

    def test_duplicate_pixels_rejected(self):
        source = self.source / "target_rodent/session_0/image.png"
        (self.source / "target_rodent/session_1/duplicate.png").write_bytes(source.read_bytes())
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            prepare(self.source, self.root / "processed", self.config)

    def test_modified_images_rejected(self):
        output = self.root / "processed"
        prepare(self.source, output, self.config)
        Image.new("RGB", (80, 60), "black").save(self.source / "non_target/session_0/image.png")
        with self.assertRaisesRegex(ValueError, "changed"):
            load_manifest(output, self.config)

    def test_center_crop_contract(self):
        # Red side bands must be cropped away, leaving only the green center square as gray luma x3.
        image = self.root / "wide.png"
        canvas = Image.new("RGB", (150, 50), (255, 0, 0))
        canvas.paste((0, 255, 0), (50, 0, 100, 50))
        canvas.save(image)
        pixels = load_image(image, self.config)
        self.assertEqual(pixels.shape, (128, 128, 3))
        self.assertEqual(pixels.dtype, np.float32)
        green = (255 * 38470 + 32768) >> 16  # same integer luma as the board
        np.testing.assert_array_equal(pixels[0, 0], [green] * 3)
        np.testing.assert_array_equal(pixels[127, 127], [green] * 3)

    def test_roi_outside_frame_rejected(self):
        config = dict(self.config, roi=[0, 0, 1000, 1000])
        with self.assertRaisesRegex(ValueError, "ROI"):
            load_image(self.source / "non_target/session_0/image.png", config)

    def test_manifest_not_overwritten(self):
        output = self.root / "processed"
        prepare(self.source, output, self.config)
        with self.assertRaisesRegex(ValueError, "exists"):
            prepare(self.source, output, self.config)

    def test_minimum_disjoint_class_groups(self):
        source = self.root / "separate"
        rng = np.random.default_rng(5)
        for label in self.config["class_names"]:
            for index in range(3):
                folder = source / label / f"{label}_{index}"
                folder.mkdir(parents=True)
                Image.fromarray(rng.integers(0, 256, (30, 40, 3), dtype=np.uint8)).save(folder / "photo.png")
        output = self.root / "separate_processed"
        prepare(source, output, self.config)
        self.assertEqual(len(load_manifest(output, self.config)), 6)


if __name__ == "__main__":
    unittest.main()
