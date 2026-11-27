# ESP32 허브 — 설치·구성

쥐 분류 트랩의 허브(Arduino Nano ESP32) 코드입니다. 팀원 원본을 카메라 Nano에 맞게 고친 것입니다(원본은 저장소에만 보관).
2026-11-27 기준. 원본 대비 수정 내역과 기능 정리는 상위 폴더 `02_ESP32.md`.

## 들어 있는 것

| 경로 | 내용 |
|---|---|
| `hub/` | **보드에 올리는 허브 코드**(`hub.ino`로 열기, 코드는 `main.cpp` 등). BLE 규약 상수는 `protocol.h`, 설정은 `config.h` |
| `hub/tools/hub_sim_test.py` | 시뮬레이션 모드 시험(시리얼 명령을 차례로 보내고 출력 확인, `pip install pyserial`) |

## 올리는 방법

1. Arduino IDE 2 → 보드 매니저에서 **Arduino ESP32 Boards 2.0.18-arduino.5** (Windows는 설치 때 나오는 DFU 드라이버 설치 허용)
2. 라이브러리 매니저에서 **PubSubClient 2.8.0**
3. `hub/hub.ino` 열고 보드 "Arduino Nano ESP32" → 업로드
4. 지금은 **시뮬레이션 모드**(`config.h`의 `kSimulate = true`): 센서·서보·Wi-Fi 없이 시리얼(115200)로 `e`(진입) `o`(문 엶) `t`(타이머) `b`/`x`(기준 저장·삭제) `c`(문 스위치) `s`(상태). 또는 `python hub/tools/hub_sim_test.py COM8`(포트 번호는 장치 관리자에서 확인)

## 실제 운용 전

- `config.h`: `kSimulate = false`, Wi-Fi 이름·비밀번호(**저장소·공유 파일에 올리지 말 것**), 로드셀 `kLoadScale`/`kLoadOffset`
- 핀: 빔 D7, 서보 D6, 문 닫힘 스위치 D2(눌림 = 닫힘 = LOW), HX711 D3/D4, I2C A4/A5
