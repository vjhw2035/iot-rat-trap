"""PC protocol tests; these do not emulate or test the physical camera."""
import io
import unittest
from pathlib import Path
import tempfile
from unittest.mock import patch

from capture import main, receive_frame, gray_to_image


class FragmentedPort:
    def __init__(self, data, chunk=3):
        self.data = io.BytesIO(data)
        self.chunk = chunk

    def read(self, size):
        return self.data.read(min(size, self.chunk))


def frame(payload, checksum=None):
    if checksum is None:
        checksum = sum(payload) & 0xFFFFFFFF
    return (f"FRAME {len(payload)}\r\n".encode() + payload
            + f"\nEND {checksum}\r\n".encode())


class ReceiverTests(unittest.TestCase):
    def test_fragmented_binary_with_marker_like_bytes(self):
        payload = bytes(range(256)) + b"\nFRAME 12\nEND 345\n"
        for chunk in (1, 3, 128):
            with self.subTest(chunk=chunk):
                port = FragmentedPort(b"\r\n" + frame(payload), chunk)
                self.assertEqual(receive_frame(port), payload)

    def test_corrupt_checksum(self):
        with self.assertRaisesRegex(ValueError, "Checksum"):
            receive_frame(FragmentedPort(frame(b"abc", checksum=0)))

    def test_invalid_lengths(self):
        for length in (0, -1, 524289):
            with self.subTest(length=length), self.assertRaises(ValueError):
                receive_frame(FragmentedPort(f"FRAME {length}\n".encode()))

    def test_truncated_transfer_times_out(self):
        with self.assertRaises(TimeoutError):
            receive_frame(FragmentedPort(b"FRAME 10\nab"), timeout=0.01)

    def test_camera_error(self):
        with self.assertRaisesRegex(RuntimeError, "capture failed"):
            receive_frame(FragmentedPort(b"ERROR: capture failed\n"))

    def test_invalid_trailer(self):
        with self.assertRaisesRegex(ValueError, "trailer"):
            receive_frame(FragmentedPort(b"FRAME 3\nabc\nWRONG 294\n"))

    def test_gray_decodes_and_rejects_wrong_size(self):
        image = gray_to_image(bytes([76]) * 128 * 128)
        self.assertEqual((image.mode, image.size), ("L", (128, 128)))
        self.assertEqual(image.getpixel((5, 5)), 76)
        with self.assertRaises(ValueError):
            gray_to_image(bytes(10))

    def test_real_jpeg_survives_transfer_and_decodes(self):
        from PIL import Image
        output = io.BytesIO()
        Image.new("RGB", (320, 240), (20, 80, 160)).save(output, "JPEG")
        payload = output.getvalue()
        received = receive_frame(FragmentedPort(frame(payload), chunk=17))
        with Image.open(io.BytesIO(received)) as image:
            image.load()
            self.assertEqual(image.format, "JPEG")
            self.assertEqual(image.size, (320, 240))

    def test_pc_capture_saves_jpeg_and_closes_port(self):
        from PIL import Image
        image_bytes = io.BytesIO()
        Image.new("RGB", (320, 240)).save(image_bytes, "JPEG")
        payload = image_bytes.getvalue()

        class Session(FragmentedPort):
            def __init__(self):
                super().__init__(b"INIT: initializing camera...\r\nREADY\r\n"
                                 + frame(payload))
                self.commands = []
                self.closed = False

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.closed = True

            def reset_input_buffer(self):
                pass

            def write(self, command):
                self.commands.append(command)
                return len(command)

        session = Session()
        with tempfile.TemporaryDirectory() as folder:
            with patch("serial.Serial", return_value=session), patch("capture.time.sleep"):
                saved = main(["--port", "TEST", "--out", folder])
            self.assertEqual(Path(saved).read_bytes(), payload)
            self.assertEqual(session.commands, [b"P", b"C"])
            self.assertTrue(session.closed)

    def test_initialization_timeout_identifies_phase(self):
        with patch("serial.Serial"), patch("capture.time.sleep"), patch(
            "capture.wait_for_line", side_effect=TimeoutError("Incomplete transfer")
        ):
            with self.assertRaisesRegex(TimeoutError, "초기화가 완료되지"):
                main(["--port", "TEST"])

    def test_invalid_jpeg_is_not_saved(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("serial.Serial"), patch("capture.time.sleep"), patch(
                "capture.wait_for_line", return_value=b"READY"
            ), patch("capture.receive_frame", return_value=b"not a JPEG"):
                with self.assertRaises(OSError):
                    main(["--port", "TEST", "--out", folder])
            self.assertEqual(list(Path(folder).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
