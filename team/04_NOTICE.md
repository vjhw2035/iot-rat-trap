# 전달사항

작성 2026-11-27. 팀 담당자별 수정 목록과 달라진 점, 다른 담당이 알아야 할 것.

## Pi / 서버 담당

**1. 이벤트 형식** — 토픽 `trap/v1/TRAP-01/event` (대문자, 11-27 `trap-01`에서 바뀜)

```json
{"trapId":"TRAP-01","location":"z-kitchen","boot":12,"uptimeMs":8450,"result":"target","species":1,"command":"hold","door":"closed","load_g":52.3,"temp_c":23.1,"humidity_pct":55.2,"lux":130.0,"battery_mv":null,"eco2":450,"tvoc":12}
```

| `result` | `species` | 뜻 | 중계에서 |
|---|---|---|---|
| `target` | 1 | 쥐 | rat |
| `other` | 2 | 쥐 아님 | non_rat |
| `empty` | 0 | 진입 감지됐으나 빈 트랩(오감지) | 진입 없이 환경값만 |
| `fail` | null | 판정 실패 | unknown |
| `periodic` | 0 | 30분 주기 전송 | 환경값만 |

- `command`: `hold` / `release` / `stay`. `door`: `open` / `closed` / `between`(→ unknown)
- `load_g`: 로드셀 보정 전이라 지금은 `null`. 음수는 제외(목록대로)
- `battery_mv`: 아직 항상 `null`
- **보고 주기 1800초(30분)**: 목록의 600초가 아님. 오프라인 판정은 35분(2100초, 전송 지연·재전송 여유 5분)
- ESP32는 `trap/v1/config`를 더 이상 듣지 않음 → 목표 번호를 보내도 무시됨. 대시보드에서 보드로 보내는 신호는 없음
- `species.py`(목록의 Nano 항목): 따로 없음. Nano 펌웨어(`camera_capture.ino`의 `publishResult`)가 판정을 바로 팀 규칙 2바이트로 바꿔 보내고, ESP32가 위 표의 `species`로 올림 → 중계는 위 표대로만 해석하면 됨

**2. 아직 실제 MQTT로 보낸 적 없음**: Wi-Fi 미설정. JSON 형식은 시뮬레이션 출력으로만 확인. 중계 프로그램은 위 예시로 모의 메시지 시험 권장

## ESP32 담당

- 팀원 원본 대신 **`ESP32/hub`를 올려야** 위 형식·ID·기능이 적용됨. 수정 내역은 `02_ESP32.md`
- 목록 항목 중 **이미 처리된 것**: TRAP-01, 쥐 가둔 뒤 빔 재차단, 주기 전송(30분). **해당 없음**: `kDefaultTargetClass`·NVS 목표 번호(코드에서 제거됨, 원본을 올린 적 있는 보드도 지금 허브는 그 값을 읽지 않음)
- **남은 것**: Wi-Fi 설정(비밀번호 커밋 금지), 로드셀 보정, 실제 운용 전 `kSimulate = false`
- Nano와 BLE 규약(직접 구현할 때): 서비스 `b4b64077-bf37-4822-ad6b-775bbddd369f`, Result(알림 2바이트) `def84749-e8b0-4a99-9346-7d8c5a387aae`, Trigger(쓰기 1바이트) `a09c821f-8dab-418e-99b7-1cfcb3621cce`. 값은 `ESP32/hub/protocol.h`, 응답 표는 `02_ESP32.md` 1절
- 업로드: Windows는 Nano ESP32 DFU 드라이버 필요(코어 폴더 `post_install.bat`을 관리자 권한으로)

## Nano 쪽에서 알려 둘 것

- 판정 시간: 진입 1회 약 8~10초(찾기·연결 1~4초 + 판정 약 6초). 빈 트랩이면 더 짧음
- 트랩 설치·이동 뒤: 비운 채로 두면 IMU가 15초 뒤 기준을 다시 찍음. 또는 ESP32 리셋(15초 뒤 저장), 문을 여는 것(15초 뒤 저장)으로도 됨. 그 15초 동안 손·사람이 화면에 보이면 안 됨
- 문이 열린 모습과 닫힌 모습이 카메라에 다르게 보이면 빈 트랩 판정이 틀릴 수 있음 → 기준을 찍을 때와 진입 때 문 상태가 같아야 함
- 모델(11-27 교체, `synth-01`): 자연 배경 시험 82.4%, 쥐 놓침 22%. 쥐를 덜 놓치는 쪽으로 골라서 비대상(고양이 등)을 가두는 경우가 늘었음 — 이때는 사람이 문을 열어 풀어 줘야 함. 실제 트랩 적외선 사진으로는 아직 확인 못 함
