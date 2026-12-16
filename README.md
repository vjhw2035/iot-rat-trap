# AI 스마트 쥐 트랩 — 카메라 판정·모델 담당 파트

팀 프로젝트(AI 스마트 트랩)에서 제가 맡은 부분을 모은 저장소입니다.
트랩 안을 촬영해 보드에서 쥐(`target_rodent`)와 비대상(`non_target`)을 가리고, 결과를 BLE로 ESP32 허브에 넘겨 문을 닫게 합니다.
허브(ESP32)·백엔드(Raspberry Pi)·대시보드는 팀원 담당이며 팀 저장소(비공개)에 있습니다.

```
[트랩 진입] → 빔 센서 → ESP32 허브 ──BLE──▶ 카메라 Nano (촬영·추론) ──판정──▶ ESP32 허브 → 문 서보 / MQTT → Raspberry Pi → 대시보드
                        (팀원)                  ★ 내 담당                    (팀원 + 내 연동 수정)        (팀원)
```

## 시연

![트랩 시연: 쥐 모형을 넣으면 문이 닫힘](docs/media/trap_demo.gif)

발표 중 라이브 시연 장면입니다. 쥐 모형을 넣으면 카메라 Nano가 판정하고 약 8초 지점에서 허브가 서보로 문을 닫습니다.
프라이버시 보호를 위해 트랩 외 영역은 흐림 처리했고, 문이 닫히는 순간은 카메라가 흔들려 흐릿합니다. 성공 사례를 시연한 장면이므로 정량 성능은 아래 표를 참고하세요. 원본 크기 영상: [trap_demo.webm](docs/media/trap_demo.webm)

<img src="docs/media/trap_hardware.jpg" alt="실제 트랩" width="420">

실제 트랩입니다. 철망 케이지 위에 브레드보드 회로와 배터리 팩 두 개를 얹었고 앞쪽의 3D 프린팅 문을 서보 모터가 닫습니다. 사진 속 쥐는 시험용 모형입니다.

## 담당

| 부분 | 한 일 |
|---|---|
| 분류 모델 | 데이터 수집·검수(NZ 야간 트레일캠, iNaturalist), MobileNetV1 α0.25·128 흑백 전이학습, 지식 증류, 트랩 배경 합성 학습, INT8 변환 |
| 카메라 Nano 펌웨어 | Arducam 촬영, 빈 트랩 기준 사진 비교와 바뀐 영역 자르기, 보드 추론, BLE 판정 응답, IMU 이동 감지 시 기준 재저장 |
| ESP32 허브 연동 | Nano 연동 모듈 `nano_link`와 예제 작성, 팀원 허브 코드에 BLE 판정 요청·시간 제한(연결 멈춤 방지)·2분류 규약·센서 읽기·주기 전송을 붙임 |

## 폴더

| 폴더 | 내용 |
|---|---|
| [firmware/nano/](firmware/nano/) | 카메라 Nano 스케치 `camera_capture/`, PC 도구 `capture.py`(USB 촬영)·`ble_test.py`(BLE 시험) |
| [firmware/esp32/](firmware/esp32/) | 허브 소스는 팀원 코드가 섞여 있어 제외. 내가 바꾼 내용은 [ESP32_CHANGES.md](docs/ESP32_CHANGES.md), 내가 만든 연동 모듈은 [`archive/esp32/trap_esp32_example/`](archive/esp32/trap_esp32_example/) |
| [firmware/libraries/](firmware/libraries/) | 빌드에 쓴 라이브러리 압축본 (Arducam_Mega 3.0.0, Chirale_TensorFLowLite 2.0.0, ArduinoBLE 2.1.1) |
| [model/](model/) | 학습 코드(`scripts/`, `tools/`), 실행별 설정·지표(`runs/`, 가중치 제외), 평가 결과(`results/`), 실제 트랩 배경·쥐 모형 사진 |
| [docs/](docs/) | 결과 요약 [RESULTS.md](docs/RESULTS.md), 방법 [METHODS.md](docs/METHODS.md), Nano 동작·BLE 규약 [NANO_HANDOFF.md](docs/NANO_HANDOFF.md), 재학습 기록 [RETRAIN_SYNTH02.md](docs/RETRAIN_SYNTH02.md), 팀 전달 문서 `team/` |
| [archive/](archive/) | 개발 중 쓰던 것: Nano 연동 모듈·예제(`esp32/trap_esp32_example/`), 진단 스케치, 맥 시험 사진, 옛 작업 메모 |

`firmware/nano/`는 팀 저장소의 최종본(2026-12-02)과 같습니다. ESP32 허브 소스는 팀원이 쓴 원본과 제 수정이 파일마다 섞여 있어 커밋 기록까지 포함해 이 저장소에서 뺐습니다. 그래서 이 저장소만으로는 허브까지 포함한 전체를 빌드할 수 없습니다.
`docs/`의 문서는 작업 당시 기록이라 경로가 옛 구조(`camera/`, `esp32/hub/`) 기준입니다.

## 보드에 올라간 모델: synth-01

| 항목 | 값 |
|---|---|
| 입력 | 128×128 흑백, 빈 트랩 기준과 비교해 자른 영역 (160~240px) |
| 크기 | INT8 약 295KB, tensor arena 125,556B |
| 자연 사진 시험 393장 (기준 0.5) | 정확도 82.4%, 쥐 놓침 22.1%, 비대상 오인 12.9% |
| 같은 시험, 보드 기준 0.3 | 정확도 83.7%, 쥐 놓침 13.6%, 비대상 오인 19.1% |
| 실제 트랩 쥐 모형 4장 (PC 재현) | 0.5 기준 1/4, 0.3 기준 2/4 |

모델별 비교는 [docs/RESULTS.md](docs/RESULTS.md)에 있습니다.

## 한계

- 그릇이 있는 실제 트랩에서는 그릇 반사가 바뀐 영역으로 잡혀 자른 사진에서 동물이 작아집니다. 쥐 모형 판정이 약한 주된 원인입니다.
- synth-02는 실제 트랩 배경으로 다시 합성했지만 기준을 통과하지 못해 보드에 올리지 않았습니다. 그릇에 휴지를 깐 배경으로 synth-03을 준비 중입니다.
- 학습 이미지와 가중치는 용량·라이선스 때문에 올리지 않았습니다. `model/runs/*`에는 설정과 지표만 있습니다.
