# ESP32 허브 묶음 — 먼저 읽기

쥐 분류 트랩의 허브(Arduino Nano ESP32) 코드입니다. 팀원 원본을 카메라 Nano에 맞게 고친 것과 원본을 함께 넣었습니다.
2026-11-27 기준, 원본 저장소 `iot-rat-trap`(비공개)에서 묶음.

## 들어 있는 것

| 경로 | 내용 |
|---|---|
| `02_ESP32.md` | **원본 대비 수정 내역(파일별)과 기능 정리**, 확인 방법(실보드/시뮬레이션), 비고 |
| `03_TODO.md` | 남은 할 일(담당별) |
| `04_NOTICE.md` | 담당별 전달사항(업링크 형식, 보고 주기 1800초, 토픽 `trap/v1/TRAP-01/event`) |
| `esp32/hub/` | **보드에 올리는 허브 코드**(`hub.ino`로 열기, 코드는 `main.cpp` 등). `CHANGES.md` = 자세한 변경·시험 기록, `tools/hub_sim_test.py` = 시뮬레이션 시험 |
| `esp32/hub_original_20261126/` | 팀원 원본 그대로(비교용, 올리지 않음) |
| `esp32/trap_esp32_example/` | ArduinoBLE로 Nano와 통신하는 예제·모듈(`nano_link`) — 허브와 별개의 참고용 |
| `esp32/ESP32_INTERFACE.md`, `esp32/README.md` | Nano와의 BLE 규약, 기준 사진 명령 설명 |

## 올리는 방법

1. Arduino IDE 2 → 보드 매니저에서 **Arduino ESP32 Boards 2.0.18-arduino.5** (Windows는 설치 때 나오는 DFU 드라이버 설치 허용)
2. 라이브러리 매니저에서 **PubSubClient 2.8.0**
3. `esp32/hub/hub.ino` 열고 보드 "Arduino Nano ESP32" → 업로드
4. 지금은 **시뮬레이션 모드**(`config.h`의 `kSimulate = true`): 센서·서보·Wi-Fi 없이 시리얼(115200)로 `e`(진입) `o`(문 엶) `t`(타이머) `b`/`x`(기준 저장·삭제) `c`(문 스위치) `s`(상태). 또는 `python esp32/hub/tools/hub_sim_test.py <포트>`

## 실제 운용 전

- `config.h`: `kSimulate = false`, Wi-Fi 이름·비밀번호(**저장소·공유 파일에 올리지 말 것**), 로드셀 `kLoadScale`/`kLoadOffset`
- 핀: 빔 D7, 서보 D6, 문 닫힘 스위치 D2(눌림 = 닫힘 = LOW), HX711 D3/D4, I2C A4/A5
