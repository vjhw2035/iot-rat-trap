# hub — 팀원 ESP32 코드 + 카메라 Nano 연동 (2026-11-26)

팀원 ESP32 허브 코드(원본: `../hub_original_20261126/`)에 카메라 Nano 연동을 합친 것입니다. 구조(빔으로 깨어남 → Nano 판정 → 문 → 센서 → MQTT → 딥슬립)는 그대로 두고, **Nano와 통신하는 부분을 카메라 Nano 규약에 맞추고, 원본의 90종 분류(animals-90) 전제를 2분류(쥐 / 비대상)로 바꿨습니다.**

- 보드: Arduino Nano ESP32 (`arduino:esp32:nano_nora`, 코어 2.0.18-arduino.5에서 컴파일 확인)
- 라이브러리: PubSubClient 2.8.0. BLE는 ESP32 코어 내장(BLEDevice, 원본과 같음)
- `hub.ino`는 Arduino IDE에서 열기 위한 빈 파일입니다(코드는 `main.cpp`).

## 바뀐 것

| 파일 | 원본 | 바꾼 뒤 | 이유 |
|---|---|---|---|
| `protocol.h` | 2바이트 명령 `[0x10, 목표 종]`, 2바이트 응답, UUID `54524150-…`, 96×96·animals-90 90종(목표 기본 68 = rat) | 카메라 Nano UUID, Trigger 값(판정 1장, `B0`/`B1`/`BF`), **응답 2바이트 `[action, species]` 팀 규칙(11-27)**: 빈 트랩 `0xFE/0`, 쥐 `0x01/1`, 쥐 아님 `0x00/2`, 실패 `0xFE/0xFF` (`kSpecies*`). 90종 번호·목표 종·96×96·arena 상수 제거 | 카메라 Nano는 2분류 + 빈 트랩 비교 |
| `ble_client.*` | 연결 → 2바이트 쓰기 → 2바이트 알림 8초 대기 → `deinit(true)` | 연결 → Trigger 1바이트 → Result 2바이트 대기(판정 12초, 기준 10초) → 끊기(11-26엔 8바이트, 11-27 팀 규칙으로 2바이트). `ble_ask(reply)`는 목표 종 인자 없이 `{action, species}`를 돌려줌. `ble_baseline()`, `ble_shutdown()` 추가. 한 부팅에서 여러 번 사용 가능 | 원본 8초는 찾기·연결 포함이라 빠듯함(1장 판정 실측 약 6초) |
| `config.h` | `kBleWaitMs = 8000`, `kConfigWaitMs = 500` | `kBleScanMs`, `kBleVoteWaitMs`, `kBleBaselineWaitMs`, ~~`kRefreshSleepSec`(30분)~~(11-27 제거), `kSimulate`, `kBaselineOnPowerOn`, `kInstallDelayMs`. `kConfigWaitMs` 제거 | |
| `main.cpp` | 타이머 깸 = 재전송만 | 타이머 깸: 재전송만(11-27, 원본과 같음 — 이전엔 기록 없으면 `B1`). 전원 켬/리셋: 15초 뒤 기준 저장(`B0`). 빈 트랩이면 문 그대로(`stay`). 시뮬레이션 루프 | 기준 사진 기능 |
| `sleep_ctl.cpp` | 재전송 때만 60초 타이머 | 원본과 같게 되돌림(11-27): 재전송 60초만. 30분 갱신 타이머는 Nano IMU 이동 감지로 대체 | |
| `uplink.*` | result: target / other / fail, `species`(animals-90 번호), 보낸 뒤 `trap/v1/config` 0.5초 듣고 `targetClass`를 NVS에 저장 | result에 `empty` 추가, **`species`는 팀 규칙 번호(1 쥐 / 2 쥐 아님 / 0 빈 트랩 / null 실패)** (11-26엔 `class` 문자열이었다가 11-27 되돌림), `targetClass` 수신·저장 제거(업링크 0.5초 단축). 시뮬레이션이고 Wi-Fi 미설정이면 JSON 출력만 | 2분류: 목표는 항상 쥐 |
| `door.*`, `sensors.cpp` | | 시뮬레이션일 때 가짜 문 스위치·센서 값 | 센서 미연결 상태 시험 |
| `break_beam.*` | | 변경 없음 | |

## 판정 → 문 → 업링크

| Nano 판정 (BLE action/species) | 문 | 업링크 `result` | `species` |
|---|---|---|---|
| 쥐 `0x01/1` | 닫기(hold) | `target` | `1` |
| 쥐 아님 `0x00/2` | 열기(release) | `other` | `2` |
| 빈 트랩 `0xFE/0` | 그대로(stay) | `empty` | `0` |
| 실패 `0xFE/0xFF`·응답 없음 | 그대로(stay) | `fail` | `null` |

업링크 예: `{"trapId":"trap-01","location":"z-kitchen","boot":12,"uptimeMs":8450,"result":"target","species":1,"command":"hold","door":"closed","load_g":52.3,"temp_c":23.1,"humidity_pct":55.2,"lux":130.0,"battery_mv":null,"eco2":450,"tvoc":12}`
시험(11-27): `sbexeb` → 빈 트랩 `0xFE species 0`·`"species":0`, 쥐 아님 `0x00 species 2`·`"species":2`, 기준 저장·삭제 정상. 쥐(`0x01/1`)는 실제 쥐가 없어 보드로는 아직 확인 못 함.

## 팀과 맞춰야 할 점

- **2분류로 통일(11-26)**: 원본은 animals-90 90종 분류(목표 종을 Pi에서 고름)를 전제로 했지만, 카메라 Nano 모델은 쥐 / 비대상 2분류(128×128)입니다. 그래서 허브도 2분류로 바꿨습니다. 목표는 항상 쥐입니다.
- **Pi 쪽 (11-27 팀 규칙)**: ① 이벤트 JSON `species` 번호: 1 → rat, 2 → non_rat, 0 → 진입 없이 환경값만(빈 트랩), null → unknown(실패) — `species.py`도 같은 번호, ② `result`(target/other/empty/fail)도 함께 옴, ③ `trap/v1/config`의 `targetClass`는 ESP32가 읽지 않음(보내도 무시됨).
- **기준 저장(`B0`) 시점 (11-26 결정: 이대로 유지)**: 깨어난 원인이 `UNDEFINED`(전원 켬·리셋 버튼·전압 저하·오류 재시작)일 때 15초 뒤 저장. 빔(`EXT0`)·타이머(`TIMER`)로 깨어날 때는 저장하지 않음. 설치 절차: 트랩을 비운 채 설치 → ESP32 리셋 → 15초 안에 화면에서 벗어나기. 알고 있는 약점: 동물이 갇힌 상태에서 전압 저하·오류로 재시작하면 그 상태가 기준이 됨(필요하면 `esp_reset_reason()`으로 리셋 버튼일 때만 저장하도록 바꿀 수 있음, `kBaselineOnPowerOn`).
- **문이 카메라에 보이는지**: 문이 열린 상태와 닫힌 상태가 카메라에 다르게 보이면, 기준을 찍을 때의 문 상태와 진입 때 문 상태가 같아야 빈 트랩 판정이 맞습니다.

## 시뮬레이션 모드 (`config.h` `kSimulate = true`, 현재 켜짐)

센서·서보·Wi-Fi 없이 흐름을 시험합니다. 딥슬립 대신 시리얼(115200) 명령을 기다립니다.

| 입력 | 동작 |
|---|---|
| `e` | 빔 끊김(진입) → Nano 1장 판정 → 문 → 가짜 센서 → 업링크 JSON 출력 |
| `t` | 타이머 깸 → 보낼 기록 있으면 재전송(11-27부터 기준 갱신 없음) |
| `b` / `x` | 기준 저장(B0) / 삭제(BF) |
| `c` | 가짜 문 닫힘 스위치 토글 |
| `s` | 상태 출력 |

실제 운용 전 `kSimulate = false`, `kWifiSsid`/`kWifiPass` 설정(진짜 비밀번호는 커밋하지 말 것).

## 실보드 시험 (11-26 밤, 시뮬레이션 모드)

- 진입(`e`) 1회 성공: 빔 → Nano 판정(비대상) → 문 열기 → 가짜 센서 → 업링크 JSON 출력 → 잠들기. **빔부터 문 동작까지 9.1초**: BLE 시작 0.25 + Nano 찾기 0.02 + 연결·서비스 확인 0.3 + Nano 판정 6.0 + 끊기 등 약 1.8 + 문 0.7.
- **ESP32 멈춤 발견·수정**: ESP32 코어 2.0.18의 `BLEClient::connect()`는 시간 제한 없이 기다린다. 연결 중 Nano가 재시작하자 ESP32가 영원히 멈춤(딥슬립도 못 가 빔에도 반응 못 함). → 요청을 별도 태스크로 돌리고 `찾기 + 대기 + kBleConnectGuardMs(10초)` 안에 안 끝나면 `fail`로 처리(문 그대로)하고 넘어감. 그 뒤 BLE는 건드리지 않고 딥슬립이 초기화(시뮬레이션은 다음 명령 때 재시작).
- Nano 없음 처리 확인: Nano가 재시작을 반복하는 동안 `e`/`b`/`t`/`x` 모두 4~6초 안에 "응답 없음 → fail/stay"로 끝나고 다음 명령 정상.
- 시험 중 Nano가 USB에서 재시작을 반복(부트로더 `0x005a` ↔ 펌웨어 `0x805a`)하고 두 번 업로드 대기 모드에 들어감 → 기준 저장·갱신·삭제의 허브 경유 시험은 아직. 원인은 헐거운 USB 젠더로 추정(펌웨어 문제 아님). 젠더 없이 직접 연결한 뒤 `tools/hub_sim_test.py`로 이어서 시험.

## 허브 경유 기준 시험 (11-26 23:50, 데스크톱 Windows, 시뮬레이션 모드)

젠더 없이 두 보드를 PC 본체에 직접 연결(ESP32 COM8, Nano COM6). 보드에는 맥에서 올린 펌웨어 그대로. `hub_sim_test.py COM8 sebetxeb` → `sexeeb` → `ete`.

- `b` 기준 저장 3/3 `saved` (4.9~5.2s, Nano 응답 2.8s)
- `x` 기준 삭제 2/2 `cleared` (0.5~2.4s)
- `t` 갱신 2/2 `kept (something differs)` — 기준과 달라 갱신 거부, 의도대로
- `e` 진입 6/7 정상(판정 7.3~8.7s). 1회는 기준 삭제 직후 진입에서 연결 멈춤 → 26s 뒤 `fail`·문 그대로 → ESP32 자체 재시작(설계대로). 이때 USB 재연결은 없었고, 같은 순서(`x` → `e`)를 다시 해도 재현되지 않음
- Nano USB 재시작 반복 없음(시험 내내 `0x805a` 유지) → 맥에서의 재시작은 젠더 탓이라는 추정과 맞음
- 기준 저장 직후에도 진입이 empty가 아님: `D` 진단 117칸 변화. 문 없는 철망 트랩이 방 안을 향해 있어 바깥이 바뀐 것(4-4의 알려진 문제, 바닥 마스크 필요). 허브 동작과는 무관

## 30분 갱신 제거 (11-27)

Nano가 IMU로 트랩 이동을 감지해 기준을 다시 찍으므로, 허브의 30분 타이머 깸(`B1`)을 없앴다. 이제 ESP32는 빔과 업로드 재전송(60초) 때만 깬다(원본과 같음). 시험: `sbett` → 저장·진입 정상, `t`는 "wake on beam only"로 바로 다시 잠. Nano 광고 간격 1022.5ms에서는 진입 1회 9~12s였고, 546.25ms로 줄인 뒤 `beeeeeb` 7/7(찾기 0.28~2.5s·연결 0.63~1.76s).

## 확인 상태

- [x] 컴파일 (플래시 41%, RAM 23%) — 2분류 변경 후에도 확인
- [x] 보드 업로드, 진입 흐름 1회, Nano 없음 처리
- [x] 허브 경유 기준 저장·갱신·삭제(`b`/`t`/`x`) — 11-26 데스크톱(위 절)
- [ ] 실제 센서·서보·Wi-Fi·MQTT (부품 연결 후)
