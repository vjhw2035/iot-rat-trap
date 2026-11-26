"""Receive one photo (QVGA JPEG, or 128x128 gray model input with --gray) from camera_capture.ino."""
import argparse
import io
from pathlib import Path
import time


MAX_IMAGE_SIZE = 512 * 1024
GRAY_SIZE = 128
THUMB_W, THUMB_H = 40, 30  # empty-check thumbnail ('D'), 8x8-pixel cells of the QVGA frame


def gray_to_image(payload, size=GRAY_SIZE):
    from PIL import Image

    if len(payload) != size * size:
        raise ValueError(f"Expected {size * size} gray bytes, got {len(payload)}")
    return Image.frombytes("L", (size, size), payload)


def read_exact(port, size, deadline):
    data = bytearray()
    while len(data) < size:
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Incomplete transfer: {len(data)}/{size} bytes")
        chunk = port.read(min(4096, size - len(data)))
        if chunk:
            data.extend(chunk)
    return bytes(data)


def read_line(port, deadline):
    data = bytearray()
    while True:
        byte = read_exact(port, 1, deadline)
        data.extend(byte)
        if byte == b"\n":
            return bytes(data).strip()
        if len(data) > 512:
            raise ValueError("Invalid header. Upload camera_capture.ino first.")


def wait_for_line(port, prefix, timeout=30):
    deadline = time.monotonic() + timeout
    while True:
        line = read_line(port, deadline)
        if line.startswith(b"ERROR"):
            raise RuntimeError(line.decode("ascii", errors="replace"))
        if line.startswith(prefix):
            return line
        if line:
            print(line.decode("ascii", errors="replace"))


def receive_frame(port, timeout=30):
    header = wait_for_line(port, b"FRAME ", timeout)
    length = int(header.split()[1])
    if not 0 < length <= MAX_IMAGE_SIZE:
        raise ValueError(f"Invalid image size: {length}")
    deadline = time.monotonic() + timeout
    payload = read_exact(port, length, deadline)
    if read_line(port, deadline) != b"":
        raise ValueError("Invalid frame separator")
    trailer = read_line(port, deadline).split()
    if len(trailer) != 2 or trailer[0] != b"END":
        raise ValueError("Invalid trailer / incomplete image")
    if int(trailer[1]) != (sum(payload) & 0xFFFFFFFF):
        raise ValueError("Checksum mismatch; image was not saved")
    return payload


def main(argv=None):
    import serial
    from serial.tools import list_ports
    from PIL import Image

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="e.g. COM5 or /dev/cu.usbmodem...")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "photos")
    parser.add_argument("--show", action="store_true", help="Open the saved photo")
    parser.add_argument("--gray", action="store_true",
                        help="128x128 8-bit gray (model input); saves .png and raw .gray")
    parser.add_argument("--infer", action="store_true",
                        help="Run the on-board INT8 model ('I'); saves the exact input image and prints the result")
    parser.add_argument("--baseline", action="store_true",
                        help="Store the current view as the empty-trap baseline ('B', kept in flash)")
    parser.add_argument("--clear-baseline", action="store_true",
                        help="Forget the baseline ('X'): back to center crop, no empty check")
    parser.add_argument("--diff", action="store_true",
                        help="Empty-check diagnostics ('D'): saves the 40x30 thumbnail and prints the ROI line")
    args = parser.parse_args(argv)
    args.gray = args.gray or args.infer

    port_name = args.port
    if not port_name:
        # The Nano's port name changes when it re-enumerates; pick it by USB vendor (Arduino) if unique.
        arduino = [p.device for p in list_ports.comports() if p.vid == 0x2341]
        if len(arduino) == 1:
            port_name = arduino[0]
    if not port_name:
        ports = list(list_ports.comports())
        if not ports:
            raise RuntimeError("시리얼 포트가 없습니다. USB 데이터 케이블과 보드 연결을 확인하세요.")
        for index, entry in enumerate(ports, 1):
            print(f"{index}: {entry.device} - {entry.description}")
        selected = int(input("아두이노에 해당하는 목록 번호를 입력하세요: "))
        if not 1 <= selected <= len(ports):
            raise ValueError("Invalid port selection")
        port_name = ports[selected - 1].device

    print(f"포트 연결: {port_name} (Arduino 시리얼 모니터는 닫아주세요.)")
    with serial.Serial(port_name, 115200, timeout=0.2, write_timeout=5) as port:
        time.sleep(2)
        port.reset_input_buffer()
        port.write(b"P")
        try:
            wait_for_line(port, b"READY", timeout=30)
        except TimeoutError as error:
            raise TimeoutError(
                "30초 동안 READY 응답이 없습니다. 카메라 초기화가 완료되지 않았습니다. "
                "사진 수신 전 단계입니다. 배선·전원·보드/라이브러리 설정을 확인하고 RESET 후 다시 실행하세요."
            ) from error
        if args.baseline or args.clear_baseline:
            port.write(b"B" if args.baseline else b"X")
            print(wait_for_line(port, b"BASELINE", timeout=30).decode())
            return None
        print("카메라 초기화 완료. 사진을 촬영합니다...")
        port.write(b"D" if args.diff else b"I" if args.infer else b"R" if args.gray else b"C")
        payload = receive_frame(port)
        result = wait_for_line(port, b"RESULT", timeout=30).decode().split() if args.infer else None
        roi_line = wait_for_line(port, b"ROI", timeout=10).decode() if args.diff else None

    args.out.mkdir(parents=True, exist_ok=True)
    stem = args.out / f"capture_{time.time_ns()}"
    if args.diff:
        if len(payload) != THUMB_W * THUMB_H:
            raise ValueError(f"Expected {THUMB_W * THUMB_H} thumbnail bytes, got {len(payload)}")
        output = stem.with_name(stem.name + "_thumb").with_suffix(".png")
        Image.frombytes("L", (THUMB_W, THUMB_H), payload).save(output)
        print(f"썸네일 저장: {output}\n{roi_line}")
        print("ROI 형식: x y 변(QVGA 픽셀) 바뀐칸수 최대차이 밝기보정 — 바뀐칸수 < 3이면 empty")
        return output
    if args.gray:
        image = gray_to_image(payload)
        stem.with_suffix(".gray").write_bytes(payload)
        output = stem.with_suffix(".png")
        image.save(output)
        kind = "gray"
    else:
        # Decode as well as checksum: reject invalid/truncated JPEGs before saving.
        with Image.open(io.BytesIO(payload)) as image:
            if image.format != "JPEG":
                raise ValueError("Received data is not JPEG")
            image.load()
        output = stem.with_suffix(".jpg")
        with output.open("xb") as target:
            target.write(payload)
        kind = "JPEG"
    print(f"저장 완료: {image.size[0]}×{image.size[1]} {kind} ({len(payload)} bytes)\n{output}")
    if result:
        _, label, target, non_target, ms, arena, _ = result
        print(f"추론 결과: {label} (target_rodent {float(target):.3f} / non_target {float(non_target):.3f}), "
              f"추론 {ms} ms, tensor arena {int(arena):,} bytes")
    if args.show:
        try:
            with Image.open(output) as photo:
                photo.show()
        except Exception as error:
            print(f"사진은 저장됐지만 미리보기를 열지 못했습니다: {error}")
    print("다시 실행하면 새로운 사진을 촬영합니다.")
    return output


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit("Cancelled")
    except Exception as error:
        raise SystemExit(
            f"ERROR: {error}\nIf initialization/capture stalls, check 3.3V, GND, "
            "CS=D10, SPI wiring, and press RESET. SDK internal waits can block."
        )
