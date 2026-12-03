# 카메라 Nano — 설치·구성

쥐 분류 트랩의 카메라 보드(Arduino Nano 33 BLE Sense Lite + Arducam Mega 3MP NoIR) 펌웨어와 PC 도구입니다.
2026-11-27 기준. 기능 정리는 상위 폴더 `01_NANO.md`.

## 들어 있는 것

| 경로 | 내용 |
|---|---|
| `camera_capture/` | **보드에 올리는 펌웨어**. 판정 모델 `model_data.cpp` 포함(synth-01) |
| `camera_diagnostic/` | 카메라 SPI 연결 점검용(촬영 기능 없음). 배선을 의심할 때만 올리고, 끝나면 `camera_capture` 다시 올리기 |
| `camera_stage_test/` | (11-30) 촬영 단계별 점검: SPI 읽기 → 센서 리셋 → 촬영·사진 크기 → 사진 데이터. 올린 뒤 시리얼 모니터(115200)에 `T`. ID는 읽히는데 사진이 안 찍힐 때 어느 단계가 문제인지 확인. 끝나면 `camera_capture` 다시 올리기 |
| `libraries/` | 쓰는 라이브러리 3개 zip(버전 고정): Arducam_Mega 3.0.0(필요 부분만), Chirale_TensorFLowLite 2.0.0, ArduinoBLE 2.1.1 |
| `capture.py` | USB로 촬영·보드 추론·기준 사진 저장/삭제 (PC ↔ Nano) |
| `ble_test.py` | PC가 ESP32 대신 BLE로 Nano에 판정·기준 명령을 보내는 시험 |
| `requirements.txt` | PC 도구용 파이썬 패키지 |

## 배선

| Arducam Mega | Nano |
|---|---|
| VCC | 3.3V |
| GND | GND |
| SCK | D13 |
| MISO | D12 |
| MOSI | D11 |
| CS | D10 |

- 선 색: 빨강 VCC, 검정 GND는 확실. 나머지는 카메라 쪽 핀 이름을 보고 연결
- 서보·적외선 조명은 Nano 3.3V에서 같이 끌어 쓰지 않기(카메라만으로 최대 약 136mA)

## 올리는 방법

1. Arduino IDE 2 → 보드 매니저에서 **Arduino Mbed OS Nano Boards 4.6.0**
2. 스케치 → 라이브러리 포함 → .ZIP 라이브러리 추가로 `libraries/`의 zip 3개 추가 (다른 버전이면 메모리·동작이 달라질 수 있음)
3. `camera_capture/camera_capture.ino` 열고 보드 "Arduino Nano 33 BLE" 선택 → 업로드. 첫 컴파일은 10분 넘게 걸림

## 확인

`pip install -r requirements.txt` 후 (시리얼 모니터는 닫고)

| 명령 | 하는 일 |
|---|---|
| `python capture.py` | 사진 한 장 → `photos/`에 저장 (`--show` 바로 열기) |
| `python capture.py --infer` | 보드에서 판정 → `추론 결과: ...` |
| `python capture.py --baseline` / `--clear-baseline` | 지금 화면을 빈 트랩 기준으로 저장 / 삭제 (트랩이 비었을 때만!) |
| `python capture.py --diff` | 빈 트랩 비교 진단(바뀐 칸 수·자르기 상자) |
| `python ble_test.py 3 1` | BLE로 판정 3번(1장씩). `baseline` / `clear`는 기준 저장·삭제 |

포트는 자동으로 찾고, 안 되면 `--port COM5`처럼 지정. 시리얼 모니터(115200)에서 한 글자 명령도 됨: `P` 상태, `C` 사진, `I` 추론, `V` 투표, `B`/`X` 기준 저장·삭제, `D` 빈 트랩 진단, `F` 갱신, `M` IMU 값
