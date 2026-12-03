# 쥐 분류 트랩 — 파일 안내

2026-11-26 기준. 두 곳에 나뉘어 있습니다.
- **카메라·보드 쪽**: `D:\study\2026_2_final_exam\IoT\project\` (이 폴더)
- **모델 학습 쪽**: `C:\Users\vjhw2\OneDrive\문서\ChatGPT\IoT\` (아래 "모델 프로젝트")
- **큰 원본 자료**: `D:\IoT_lila\` (NZ Trailcams MegaDetector 결과)

## 1. 문서
| 파일 | 내용 |
|---|---|
| [ROADMAP.md](ROADMAP.md) | 전체 작업 목록과 진행 상태 |
| [METHODS.md](METHODS.md) | 적용한 방식·결정 사항 한눈에 보기 (카메라 처리, 데이터, 전처리, 모델, 경량화, 실험 기록) |
| [camera/HANDOFF.md](camera/HANDOFF.md) | 펌웨어 명령·BLE 사양·실측값·주의 사항 |
| [camera/RETRAIN_SYNTH02.md](camera/RETRAIN_SYNTH02.md) | (11-30) 실제 트랩 배경 합성 재학습 설계(데스크톱 실행용). 배경·쥐 모형 사진 `camera/photos/trap_20261130/` |
| [team/](team/) | **팀 공유용(11-27)**: `01_NANO.md` Nano 기능·비고, `02_ESP32.md` 원본 대비 수정 내역·기능·비고, `03_TODO.md` 남은 할 일, `04_NOTICE.md` 담당별 전달사항 |
| 모델 프로젝트 `README.md` | 학습 파이프라인 사용법 |
| 모델 프로젝트 `tools/README.md` | 보조 스크립트 설명 |
| 모델 프로젝트 `handoff/` | 2026-11-23 인수인계 원본(ChatGPT 작업분) |

## 2. 보드 펌웨어 (Nano 33 BLE Sense Lite) — `camera/camera_capture/`
| 파일 | 역할 |
|---|---|
| `camera_capture.ino` | **현재 쓰는 펌웨어.** 촬영(C·R), 추론(I), 여러 장 투표(V), BLE 송신·트리거, 빈 트랩 기준(B·X·D)과 자동 자르기 |
| `trap_types.h` | 함수 시그니처에 쓰는 타입(Roi, Label) |
| `camera_guard.h` | 카메라 SDK 무한 대기 방지(타임아웃) |
| `imu_lsm9ds1.h` | 보드 IMU(LSM9DS1) 가속도 한 번 읽기 — 트랩 이동 감지 재저장용(11-27) |
| `model_data.cpp`, `model_data.h` | 보드에 들어가는 INT8 모델(`runs/a025-128-kd-01` 배포용 1채널) — 재학습하면 이 두 파일을 교체 |

업로드: arduino-cli `compile -u -p COM6 --fqbn arduino:mbed_nano:nano33ble --libraries <Arducam_Mega 압축 푼 폴더> camera_capture`
필요 라이브러리: Arducam_Mega 3.0.0(`camera/libraries/Arducam_Mega_3.0.0_minimal.zip`), Chirale_TensorFLowLite 2.0.0, ArduinoBLE 2.1.1

| 그 외 | 역할 |
|---|---|
| `camera/camera_diagnostic/` | SDK 없이 SPI만으로 카메라 응답을 보는 진단용 스케치(문제 생길 때만) |

## 3. PC 쪽 보드 도구 — `camera/`
| 파일 | 역할 |
|---|---|
| `capture.py` | USB로 촬영·저장. 기본 JPEG, `--gray` 모델 입력 흑백, `--infer` 보드 추론 결과까지, `--baseline`/`--clear-baseline`/`--diff` 빈 트랩 기준. `--port` 생략 시 Arduino 포트 자동 선택 |
| `pc_infer.py` | 보드 모델(`model_data.cpp`)을 PC에서 실행, `--crop`으로 영역 잘라 시험 (맥: TF 2.16.2 venv) |
| `run_ble_test.command` | 맥: 터미널 앱에서 BLE 시험 실행(Claude 세션 안에선 블루투스 권한 때문에 강제 종료됨). 기본 `3 3`, `BLE_ARGS="baseline"` 등으로 인자 변경 |
| `ble_test.py` | ESP32 대신 PC 블루투스로 BLE 결과 받기·촬영 요청 (`py -3.12 ble_test.py [횟수] [장수]`), `baseline`/`clear`로 빈 트랩 기준 저장·삭제 |
| `test_capture.py` | `capture.py` 수신 규약 단위 테스트 |
| `spyder_capture.py` | Spyder에서 F5로 `capture.py` 실행하는 바로가기 |
| `requirements.txt` | pyserial, Pillow |
| `photos/` | 시험 촬영 결과(아래 표) |

| `photos/` 하위 | 내용 |
|---|---|
| `original_20261120/` | 처음 직접 찍은 JPEG 4장 |
| `patch_test/` | 타임아웃 패치 후 연속 촬영 시험 |
| `rgb96_test/`, `crop96_test*/` | 96×96 눌러넣기 vs 가운데 자르기 비교(현재 방식 이전) |
| `focus_test/` | 근접 초점 확인 |
| `gray96_test/`, `gray128_test/` | 흑백 입력 PC 일치 확인(96 → 현재 128) |
| `infer_test/` | 보드 추론 입력 이미지(PC 결과 비교용) |
| `mac_20261126/` | 맥에서 찍은 것: 밤 어두운 화면, 천장, 철망 트랩(빈 트랩·휴대폰 화면 생쥐·참새), `_thumb` = `D` 썸네일 |

## 3-1. ESP32 쪽 (ESP32 담당에게 넘길 것) — `esp32/`
| 파일 | 역할 |
|---|---|
| `hub/` | **팀원 ESP32 허브 코드 + 카메라 Nano 연동**(빔·문·센서·MQTT·딥슬립). 바뀐 내용 `hub/CHANGES.md` |
| `hub_original_20261126/` | 팀원 원본 그대로(비교용) |
| `README.md` | **먼저 읽을 것**: 들어간 기능 표, API, 기준 사진 `0xB0`/`0xB1`/`0xBF` 설명, Nano 전원 동작, 실보드 시험 결과 |
| `ESP32_INTERFACE.md` | BLE 규약(바이트 단위), 판정별 동작 제안, 같이 정할 점 |
| `trap_esp32_example/nano_link.h`, `.cpp` | 기존 ESP32 스케치에 복사해 쓰는 BLE 모듈(ArduinoBLE, `update()` 한 줄) |
| `trap_esp32_example/trap_esp32_example.ino` | 사용 예제: 진입 센서 자리(D2), RGB LED, 문 동작 stub, 시리얼 `v`/`b`/`x` |

컴파일: `arduino-cli compile --fqbn arduino:esp32:nano_nora esp32/trap_esp32_example` (코어 arduino:esp32 2.0.18-arduino.5)

## 4. 사진 검수 — `photo_review/`
| 파일 | 내용 |
|---|---|
| `IoT_photo_review.csv` | **현재 검수 시트.** iNat·NZ 사진별 판정(사용/보류/제외)·이유·그룹 |
| `IoT_photo_review_v1.csv`, `.jpg` | 처음 30장 판정(이전 버전) |

## 5. 모델 프로젝트 — 코드
| 파일 | 역할 |
|---|---|
| `config.json` | 분류(2개), 입력 128, α 0.25, 사전학습 가중치 URL·해시, 분할 비율 |
| `scripts/common.py` | 전처리 규약(가운데 자르기 → 128 → 흑백) — 보드와 같아야 함 |
| `scripts/collect_inaturalist.py` | iNaturalist 후보 사진 받기(쥐 3종 + 비대상 4종) |
| `scripts/prepare_dataset.py` | `data/raw` → 그룹 단위 학습/검증/시험 분할(`data/processed/manifest.csv`) |
| `scripts/train_teacher.py` | 선생 모델(EfficientNetB0) 학습·예측 저장 |
| `scripts/train.py` | 학생 모델 학습(`--teacher`면 증류), INT8 변환, `model_data.cpp` 생성 |
| `scripts/export_int8.py` | 학습된 run을 다시 INT8로 내보내기 |
| `scripts/evaluate.py`, `predict.py` | INT8 평가(검증/시험), 사진 한 장 예측 |
| `tests/` | 데이터 규약 테스트, 합성 데이터 전체 경로 점검(smoke) |
| `tools/` | 데이터 받기·모아보기·판정 기록·모델 비교 실험 스크립트(일회성 기록) |

## 6. 모델 프로젝트 — 데이터
| 폴더 | 내용 | 크기 |
|---|---|---|
| `data/raw/` | **학습에 쓰는 사진.** `<분류>/<그룹>/` (쥐 1,219·비대상 1,310) | 129MB |
| `data/processed/` | 분할 결과 `manifest.csv`·`dataset.json`(+ NZ 2차 추가 전 백업) | 0.5MB |
| `data/inbox/` | iNaturalist 후보 원본 + 출처 JSON, `_sheets/` 모아보기 | 99MB |
| `data/inbox_nz_crop/`, `inbox_nz_crop2/` | NZ 잘라낸 후보 1차·2차, `_review/`·`_sheets/` 모아보기 | 58MB·64MB |
| `data/inbox_nz/` | NZ 원본 샘플 144장(초기 확인용, 학습엔 안 씀) | 185MB |
| `models/pretrained/` | 사전학습 가중치(α0.25·128 사용 중, α0.1·96은 이전 것) | — |

## 7. 모델 프로젝트 — 학습 결과 `runs/`
| 폴더 | 내용 |
|---|---|
| **`a025-128-kd-01/`** | **현재 최종 후보.** 증류 학생 모델, 검증 INT8 81.2%. `model_int8.tflite`·`model_data.cpp`(보드용), `previous_export/` |
| `teacher-01/` | 선생 EfficientNetB0(검증 93.6%)과 학습 분할 예측 |
| `a025-128-01`, `a025-128-02` | α0.25·128 증류 전 학습 |
| `baseline-01`, `finetune-01`, `finetune-02` | 처음 모델(α0.1·96) 실험 |
| `compare/`, `distill/` | 모델 비교·증류 실험 산출물 |
| `smoke-*` (11개) | 합성 데이터 점검 산출물(실제 모델 아님) |
| `logs/` | 각 학습 실행 로그 |

## 8. 큰 원본 — `D:\IoT_lila\`
| 파일 | 내용 |
|---|---|
| `nz-trailcams_mdv5a...json` (+ `.zip`) | NZ Trailcams 전체 MegaDetector 결과(약 950MB) |
| `nz_single_animal.csv` | 위에서 뽑은 "동물 한 마리" 색인(NZ 추가 수집 때 사용) |
| `build/` | 펌웨어 빌드 산출물(메모리 분석용, 다시 만들 수 있음) |

## 9. 필요 없어지면 지워도 되는 것 (지금은 그대로 둠)
- `runs/smoke-*` 11개(약 100MB) — 합성 점검 결과, 언제든 다시 생성 가능
- `data/inbox_nz/`(185MB) — 초기 확인용 샘플, 학습에 안 씀
- `D:\IoT_lila\build\`, `nz_md_rde.zip`(114MB, 압축 푼 JSON과 중복)
- `camera/__pycache__/`, `scripts/__pycache__/`
