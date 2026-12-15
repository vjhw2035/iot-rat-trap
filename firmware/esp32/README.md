# ESP32 허브 — 소스 제외 안내

허브(Arduino Nano ESP32) 코드는 팀원이 작성한 원본에 제가 카메라 Nano 연동을 붙인 것입니다.
원본과 수정이 파일마다 섞여 있어 이 저장소에는 소스를 올리지 않았습니다.

| 보려는 것 | 위치 |
|---|---|
| 허브에서 내가 바꾼 것 (파일별 변경 이유, BLE 규약, 판정 → 문 → 업링크 표, 실보드 시험 기록) | [docs/ESP32_CHANGES.md](../../docs/ESP32_CHANGES.md) |
| 내가 만든 ESP32 쪽 Nano 연동 모듈과 예제 스케치 | [archive/esp32/trap_esp32_example/](../../archive/esp32/trap_esp32_example/) |
| BLE 규약 (바이트 단위) | [archive/esp32/ESP32_INTERFACE.md](../../archive/esp32/ESP32_INTERFACE.md), [docs/NANO_HANDOFF.md](../../docs/NANO_HANDOFF.md) |
