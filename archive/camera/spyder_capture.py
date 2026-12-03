"""Spyder에서 이 파일을 열고 F5로 실행하세요."""
from pathlib import Path
import sys

# None이면 실행할 때 포트 목록에서 선택합니다.
# 포트를 고정하려면 예: PORT = "/dev/cu.usbmodem12301"
PORT = None
SHOW_PHOTO = True
SAVE_FOLDER = Path(__file__).resolve().parent / "photos"


def run():
    # Spyder의 작업 폴더 설정과 무관하게 같은 폴더의 수신기를 찾습니다.
    folder = str(Path(__file__).resolve().parent)
    if folder not in sys.path:
        sys.path.insert(0, folder)
    from capture import main

    arguments = ["--out", str(SAVE_FOLDER)]
    if PORT:
        arguments.extend(["--port", PORT])
    if SHOW_PHOTO:
        arguments.append("--show")
    try:
        main(arguments)
    except KeyboardInterrupt:
        print("촬영을 취소했습니다.")
    except Exception as error:
        print(f"오류: {error}")
        print("시리얼 모니터를 닫았는지, 보드 포트가 맞는지 확인하세요.")
        print("INIT 또는 CAPTURE에서 멈춘 경우 배선을 확인하고 보드 RESET을 누른 뒤 다시 실행하세요.")


if __name__ == "__main__":
    run()
