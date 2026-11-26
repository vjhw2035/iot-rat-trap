# IoT 쥐 분류 트랩 — 보드 키트

Arduino Nano 33 BLE Sense Lite + Arducam Mega 3MP NoIR로 트랩 안을 촬영하고, 보드에서 INT8 모델(MobileNetV1 α0.25·128)로 `target_rodent` / `non_target`을 분류해 BLE로 보냅니다. 빈 트랩은 기준 사진과 비교해 거르고(`empty`), 바뀐 영역만 잘라 분류합니다.

| 문서 | 내용 |
|---|---|
| [CONTINUE.md](CONTINUE.md) | 다른 PC(맥)에서 이어하기, 현재 상태, 정한 것 |
| [ROADMAP.md](ROADMAP.md) | 전체 작업 목록과 진행 상태 |
| [METHODS.md](METHODS.md) | 전처리·데이터셋·학습·경량화 방법 |
| [FILES.md](FILES.md) | 파일별 역할 |
| [camera/HANDOFF.md](camera/HANDOFF.md) | 펌웨어 동작과 시리얼/BLE 규약, 실측 기록 |

모델 학습 코드와 데이터셋은 이 저장소에 없습니다(별도 모델 프로젝트).
