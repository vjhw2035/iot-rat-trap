# ESP32 쪽 코드 — 들어간 기능 정리 (ESP32 담당에게 넘기는 묶음)

> **2026-11-26 추가**: 팀원 ESP32 허브 코드에 카메라 Nano 연동을 합친 것이 [`hub/`](hub/)입니다(바뀐 내용: [hub/CHANGES.md](hub/CHANGES.md)). 아래 `nano_link`는 계속 연결해 두는 방식의 참고 구현이고, 실제 허브는 팀원 구조(일 있을 때만 연결 + 딥슬립)를 따릅니다. BLE 규약·Nano 동작 설명은 그대로 유효합니다.

카메라 Nano(`RatTrap-Nano`)와 BLE로 통신하는 ESP32(**Arduino Nano ESP32**) 쪽 코드입니다. 2026-11-26 두 보드를 실제로 연결해 아래 기능을 모두 시험했습니다.

| 파일 | 내용 |
|---|---|
| `trap_esp32_example/nano_link.h`, `nano_link.cpp` | **기존 스케치에 그대로 복사해 쓰는 모듈** (Nano 찾기·연결·재연결, 요청, 결과 해석) |
| `trap_esp32_example/trap_esp32_example.ino` | 사용 예제 — 진입 센서 자리, RGB LED, 문 동작 자리, 30분 기준 갱신, 시리얼 시험 명령 |
| `ESP32_INTERFACE.md` | BLE 규약(바이트 단위)과 판정별 동작 제안, 같이 정할 점 |

## 1. 빠른 시작

- 보드 코어: Arduino IDE 보드 매니저 → **Arduino ESP32 Boards**(`arduino:esp32`, 2.0.18-arduino.5에서 확인) → 보드 **Arduino Nano ESP32**
- 라이브러리: **ArduinoBLE**(2.1.1에서 확인). ESP32 코어의 `BLEDevice.h`·NimBLE와 한 스케치에 섞지 말 것
- 예제 업로드 후 시리얼 모니터(115200)에서:

| 입력 | 동작 |
|---|---|
| `v` | 1장 촬영·판정 요청 |
| `b` | 지금 화면을 빈 트랩 기준으로 저장(**트랩이 비어 있을 때만**) |
| `r` | 기준 갱신(여전히 비어 보일 때만 갱신) |
| `x` | 기준 삭제 |

D2를 GND에 닿게 하면 진입 센서 반응으로 처리합니다. RGB LED: 빨강 쥐 / 초록 비대상 / 파랑 빈 트랩 / 흰색 기준 저장·삭제 / 꺼짐 = Nano 미연결.

## 2. 기존 코드에 합치는 법

```cpp
#include "nano_link.h"

void onNanoResult(const nano_link::Result& r) { /* r.label에 따라 문 제어 */ }
void onNanoState(bool connected) { /* 연결 상태 표시 */ }

void setup() {
  nanoLink.begin(onNanoResult, onNanoState);   // BLE 시작 + Nano 검색
}
void loop() {
  nanoLink.update();                           // 매 loop 호출 (긴 delay() 피하기)
  if (/* 진입 센서 반응 */) nanoLink.requestVote(3);
}
```

예제의 `MERGE` 주석이 옮길 자리입니다.

## 3. 들어간 기능

| 기능 | API (`nanoLink.`) | Nano로 보내는 값 | 응답 `r.label` | 실측 (요청→응답) |
|---|---|---|---|---|
| Nano 자동 검색·연결 | `begin()`, `update()` | — | `onNanoState(true)` | 부팅 후 수 초 |
| 끊기면 자동 재연결 | `update()` | — | `onNanoState(false)` → `(true)` | Nano 재시작 직후 재연결 확인 |
| 촬영·판정 (기본 1장, 2~5장이면 평균) | `requestVote(n)` | `0x01`~`0x05` | `TargetRodent` / `NonTarget` / `Empty` | 1장 5.9~6.0초 (3장이면 11~14초, 빈 트랩 3장 3.8~4.4초) |
| **기준 저장** | `requestBaseline()` | **`0xB0`** | `BaselineSet` | 2.6~2.9초 (+ 재연결 2~7초, 아래 4절) |
| 기준 갱신 | `requestRefresh()` | `0xB1` | `BaselineRefreshed` (`value` 1 = 갱신, 0 = 유지) | 2.8초 |
| 기준 삭제 | `clearBaseline()` | `0xBF` | `BaselineCleared` | 즉시 (+ 재연결) |
| 응답 없음 처리 | — | — | `Timeout` (모듈이 만듦) | Nano가 요청 중 끊기면 즉시 |
| 중복 요청 막기 | `busy()` | — | 요청 함수가 `false` 반환 | 확인 |
| 요청 안 한 결과도 전달 | — | — | `r.requested == false` | 확인 |
| 연결 상태 | `connected()` | — | — | — |

`Result` 필드(11-27, Nano 응답 2바이트 `[action, species]`): `label`, `action`, `species`(1 쥐 / 2 쥐 아님 / 0 빈 트랩 / 0xFF 실패), `value`(기준 응답의 둘째 바이트), `requested`, `elapsedMs`. 규약: [ESP32_INTERFACE.md](ESP32_INTERFACE.md) 4절.
시간 제한: 투표 `5 + 8×장수`초, 기준 저장·갱신·삭제 10초.

## 4. 빈 트랩 기준 사진 — `0xB0` / `0xB1` / `0xBF`

Nano는 빈 트랩 사진(40×30 썸네일, **기준**)을 기억하고, 촬영할 때마다 비교합니다. 바뀐 칸이 없으면 추론 없이 `Empty`(약 4초)로 답하고, 바뀐 칸이 있으면 그 주변만 잘라 판정합니다. 기준은 Nano 플래시에 저장되어 전원을 꺼도 남습니다.

### `0xB0` 기준 저장 — `requestBaseline()`
- Nano 동작: 카메라 깨움 → 썸네일 1장 → 기준으로 채택 → **`BaselineSet` 응답** → BLE 연결을 일부러 끊고 플래시에 저장 → 다시 광고 → ESP32 모듈이 자동 재연결
- 연결을 끊는 이유: 플래시 지우기(약 85ms) 동안 Nano CPU가 멈추는데, 연결된 상태에서 쓰면 3번 중 1번꼴로 Nano BLE가 영영 멈췄음(11-26 실측). 끊고 쓰도록 고친 뒤 6/6 정상.
- 그래서 `BaselineSet`을 받은 뒤 **2~7초 동안은 `connected()`가 false** → 그동안 요청 함수는 `false`를 반환합니다. 진입 센서가 그 사이 반응하면 재연결 후 다시 요청하도록 처리하세요.
- **언제 보내나**: 트랩을 설치·이동한 직후, 비대상을 풀어주고 문을 재설정한 뒤(ROADMAP 5-5), 사용자가 대시보드에서 "기준 재설정"을 눌렀을 때(ROADMAP 5-4)
- **보내면 안 될 때**: 트랩 안에 무언가 있을 때, 사람 손이 카메라에 보일 때, 진입 센서가 반응 중일 때. 동물이 있는 화면을 저장하면 그 동물을 "빈 상태"로 기억해 이후 `Empty`로 놓칩니다.
- 응답의 `value` = 기준 사진 평균 밝기(0~255). 매우 어두우면(조명 꺼짐) 기준이 잘못 찍힌 것일 수 있음.

### `0xB1` 기준 갱신 — `requestRefresh()`
- (11-27 변경) 30분마다 보낼 필요 없음: Nano가 IMU로 트랩 이동을 감지해 멈춘 뒤 스스로 기준을 다시 찍습니다. 허브는 30분 타이머를 뺐고, 예제의 30분 갱신은 남아 있지만 쓰지 않아도 됩니다. 수동으로 보내면 여전히 동작합니다.
- 지금 화면이 여전히 비어 보이면 갱신(`value` 1), 바뀐 칸이 있으면 유지(0). 동물이 있어도 기준에 흡수하지 않습니다. 갑작스러운 변화(트랩 이동, 바깥 물건 이동)는 `0xB0`으로 다시 저장해야 합니다.
- 갱신 2회(약 1시간)마다 플래시에 저장하며, 이때도 `0xB0`처럼 연결이 잠깐 끊겼다 다시 붙습니다.

### `0xBF` 기준 삭제 — `clearBaseline()`
- 빈 트랩 비교와 자동 자르기를 끄고 예전 방식(가운데 자르기)으로 판정합니다. 이 상태에서는 `Empty`가 나오지 않습니다. 플래시를 지우므로 연결이 잠깐 끊깁니다.

### 다른 경로
- ESP32 없이 시험할 때는 휴대폰 LightBlue로 Trigger에 `B0`을 써도 됩니다. **ESP32가 연결돼 있으면 휴대폰으로 Nano에 접속할 수 없습니다**(Nano는 한 번에 한 기기만).
- PC USB: `camera/capture.py --baseline` / `--clear-baseline` / `--diff`.

## 5. Nano 전원 동작 (ESP32가 알아둘 것)

- Nano는 평소 얕은 잠: CPU는 100ms씩 쉬고 카메라는 저전력, BLE는 546.25ms 간격으로 광고만 함(11-27, 이전 200ms). 허브(`hub/`)는 일이 있을 때만 연결했다 끊고 딥슬립하므로, Nano는 **ESP32가 연결해 요청할 때만 카메라를 깨워 일합니다.** (계속 연결해 두는 경우를 위해 넣었던 연결 간격 100~200ms 요청은 허브 구조에서 서비스 확인만 느리게 해서 11-26에 뺐음)
- 그래서 요청마다 카메라를 다시 켜느라 1.5~2초가 더 걸립니다(위 실측에 포함).
- Nano 전원 LED는 일부러 꺼 둠 — 꺼져 보여도 정상.

## 6. 2026-11-26 실보드 시험 결과

| 시험 | 결과 |
|---|---|
| 연결, 3장 투표 / 1장 판정 | 정상 (1장 5.9~6.0초, USB·BLE 같음) |
| `0xB0` 6회 연속 (응답 + 재연결) | 6/6 (요청→재연결 4.3~4.7초) |
| `0xB0` 뒤 빈 트랩 투표 | `Empty` |
| `0xBF` 뒤 투표 | `Empty` 아님(가운데 자르기 판정) |
| `0xB1` (빈 트랩 / 바깥 변화) | 갱신 / 유지 — 의도대로 |
| Nano USB로 만든 결과 | ESP32에 `requested=false`로 전달 |
| 요청 중 Nano 재시작 | `Timeout` 즉시 → 재연결 → 투표 정상 |

## 7. ESP32 담당이 만들 것 / 같이 정할 것

- 진입 센서 → `requestVote()`, 판정 → 문 제어(서보 등), Pi로 결과 전달
- 풀어준 뒤 자동 `requestBaseline()`, 대시보드 "기준 재설정" → `requestBaseline()`
- 사람이 트랩을 다루는 동안의 결과 무시 규칙, 애매한 점수(0.5 근처)·`Timeout` 처리
- 자세한 규약·제안: [ESP32_INTERFACE.md](ESP32_INTERFACE.md)
