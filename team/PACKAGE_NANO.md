# 카메라 Nano 묶음 — 먼저 읽기

쥐 분류 트랩의 카메라 보드(Arduino Nano 33 BLE Sense Lite + Arducam Mega 3MP NoIR) 펌웨어와 PC 도구입니다.
2026-11-27 기준, 원본 저장소 `iot-rat-trap`(비공개)에서 묶음.

## 들어 있는 것

| 경로 | 내용 |
|---|---|
| `01_NANO.md` | **기능 정리** — 무엇을 하는지, 어떻게 확인했는지(실보드/시뮬레이션), 비고 |
| `03_TODO.md` | 남은 할 일(담당별) |
| `04_NOTICE.md` | 담당별 전달사항(BLE 규약, 업링크 형식 등) |
| `camera/HANDOFF.md` | 펌웨어 명령·BLE 사양·실측값·주의 사항(자세한 기록) |
| `camera/camera_capture/` | **보드에 올리는 펌웨어**. 모델 `model_data.cpp` 포함(runs/a025-128-synth-01) |
| `camera/camera_diagnostic/` | 카메라 SPI 연결 점검용(촬영 기능 없음). 배선 확인할 때만 |
| `camera/libraries/` | 쓰는 라이브러리 3개 zip(버전 고정): Arducam_Mega 3.0.0(필요 부분만), Chirale_TensorFLowLite 2.0.0, ArduinoBLE 2.1.1 |
| `camera/capture.py` 등 | PC 도구: `capture.py`(USB 촬영·추론·기준 사진), `ble_test.py`(PC를 ESP32 대신으로 BLE 시험), `pc_infer.py`(보드 모델을 PC에서 실행), `test_capture.py` |

## 올리는 방법

1. Arduino IDE 2 → 보드 매니저에서 **Arduino Mbed OS Nano Boards 4.6.0**
2. 스케치 → 라이브러리 포함 → .ZIP 라이브러리 추가로 `camera/libraries/`의 zip 3개 추가 (다른 버전이면 메모리·동작이 달라질 수 있음)
3. `camera/camera_capture/camera_capture.ino` 열고 보드 "Arduino Nano 33 BLE" 선택 → 업로드. 첫 컴파일은 10분 넘게 걸림
4. 확인: `pip install -r camera/requirements.txt` 후 `python camera/capture.py --infer` → `추론 결과: ...`

배선: VCC→3.3V, GND→GND, SCK→D13, MISO→D12, MOSI→D11, CS→D10 (`camera/HANDOFF.md` 4절)
