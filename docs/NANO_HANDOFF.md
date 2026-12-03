# Claude 인수인계: Nano 33 BLE + Arducam Mega NoIR 촬영

정리일: 2026-11-23 (한국 시간). 이 문서는 사용자와의 대화 및 현재 작업 폴더의 실제 파일을 기준으로 작성했다.

## 1. 먼저 읽을 현재 상태

- 당장 목표는 **카메라로 사진 한 장 촬영 → USB로 Mac 수신 → JPG 저장/확인**이다. AI 분류·BLE·서보 제어는 아직 이 코드에 구현하지 않았다.
- 사용자 보드는 프로젝트 자료상 **Arduino Nano 33 BLE Sense Lite**, 카메라는 **Arducam Mega 3MP SPI M12 NoIR**다. 실제 제품 실크/리비전 사진은 확인하지 않았다.
- 사용자가 직접 수행한 SPI 진단에서 **100kHz와 1MHz 양쪽 모두 `STABLE_3MP`**, `ID=0x84`, `STATE=0x22`를 보고했다. 한 속도만 성공했다고 다시 묻거나 속도 문제로 단정하지 말 것.
- 대화상 마지막 촬영 실행 기록은 `INIT: initializing camera...` 뒤 30초 READY 타임아웃이다. `camera.begin()`에서 반환하지 않는 것으로 추정되지만, 내부 어느 대기인지 아직 계측하지 않았다.
- **중요한 최신 파일 증거:** 현재 photos 폴더에 JPEG 4장이 존재한다. 2026-11-23 인수인계 작성 시 4장 모두 Pillow 전체 디코딩 성공, 320×240 확인. 사용자가 이 파일의 생성 경위나 촬영 성공을 대화에서 명시적으로 설명하지는 않았다. 현재도 반드시 실패 중이라고 가정하지 말고, 먼저 이 사진이 실제 촬영 결과인지와 가장 최근 실행 결과를 확인할 것. 이미지 장면 자체는 검토하지 않았다.
- 마지막으로 해결한 문제는 Python 문법 오류였다. 사용자가 `capture.py` 첫 줄에 `4`를 넣어 `4"""Receive...`가 되어 있었다. 숫자를 제거했고 Python 파일 문법 검사를 통과했다. 그 이후 사용자 실행 결과는 아직 없다.

## 2. 프로젝트 전체 맥락

AI로 목표 동물종을 식별하는 트랩도어 및 설치 위치 추천 프로젝트다. 초기 시연은 트랩 안에 동물 인쇄 사진을 두는 방식으로 계획했다.

| 장치 | 계획된 역할 |
|---|---|
| ESP32 | 진입 센서, 도어 서보, 환경 데이터, BLE/Wi-Fi 통신 |
| Nano 33 BLE Sense Lite | 카메라 촬영, 향후 온디바이스 동물 분류, 결과 전송 |
| Raspberry Pi 5 2GB | 기록 저장, 대시보드, 설치 위치 분석 |

장기 계획에서 Nano↔ESP32는 BLE, ESP32↔Pi는 Wi-Fi다. 이번 묶음은 카메라 단독 시험만 포함한다. 예전 별개 과제인 A/B proximity BLE 중앙장치 코드와 물리 실험 보고서는 관련 없어서 제외했다.

## 3. 실제 환경과 경로

원래 작업 폴더:
`/Users/user1/Downloads/4-2학습도우미/iot_camera_test`

macOS 파일 이름은 한글 분해형으로 저장될 수 있으므로 파일을 찾을 때 실제 디렉터리 목록을 확인한다.

- Mac + Anaconda Spyder. Python `/opt/anaconda3/bin/python` (Python 3.13 계열).
- 설치 확인됨: pyserial 3.5, Pillow 11.1.0.
- Arduino IDE에 동봉된 CLI:
  `/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli`
- 설치된 보드 코어: `arduino:mbed_nano` 4.6.0.
- 컴파일 대상 FQBN: `arduino:mbed_nano:nano33ble`.
- 설치된 카메라 SDK: `/Users/user1/Documents/Arduino/libraries/Arducam_Mega`, version 3.0.0.
- 기존 USB 포트: `/dev/cu.usbmodem14101`. 연결/노트북 변경 시 달라질 수 있다.
- 원래 `spyder_capture.py`는 위 Mac 포트로 고정되어 있었으나, **전달본만 `PORT = None`으로 변경**하여 실행할 때 포트를 선택하도록 했다. 원본 작업 파일의 포트 설정은 보존했다.

## 4. 배선과 전원

| Arducam Mega | Nano |
|---|---|
| VCC | 3.3V / +3V3 |
| GND | GND |
| SCK | D13 |
| MISO | D12 |
| MOSI | D11 |
| CS | D10 |

이는 Mega SPI 모듈 기준이다. 라즈베리파이용 CSI 리본 NoIR 카메라에는 적용되지 않는다. NoIR는 IR 차단 필터가 없다는 광학적 특성이며 연결 규격을 뜻하지 않는다.

- SPI 신호용 레벨 변환기는 이 3.3V 구성에서 필요하지 않다.
- 카메라 소비 전류(제조사 Mega-3MP 표 약 56~136mA)와 GPIO 핀당 15mA 한도는 다르다. 전원은 GPIO가 아닌 3.3V 전원 핀에서 공급한다.
- 3.3V 레귤레이터 IC의 정격 전체가 외부 부하 허용 전류라는 뜻은 아니다. USB 공급, 보드 자체 소비, 발열, 실제 보드 리비전까지 고려해야 한다.
- 서보 및 고출력 IR 조명까지 Nano 3.3V에서 함께 공급하지 않는다.
- RESET 버튼 한 번은 보드 재시작이다. 카메라 전원이 반드시 꺼지는 것은 아니다. 완전 전원 재인가 시험 시 별도 카메라 전원도 함께 끄도록 안내했으나 결과는 미확인이다.

## 5. 파일별 역할

| 파일 | 용도 |
|---|---|
| camera_capture/camera_capture.ino | 사진 촬영용 펌웨어. Arduino IDE에서 이 파일을 업로드 |
| camera_diagnostic/camera_diagnostic.ino | SDK 초기화 없이 SPI 레지스터 직접 읽기. 촬영 기능 없음 |
| capture.py | USB 명령 송신, 프레임 수신, 길이/체크섬/JPEG 검증, 저장 |
| spyder_capture.py | Spyder F5용 진입점. capture.main() 호출 및 사진 자동 열기 설정 |
| requirements.txt | pyserial, Pillow 버전 범위 |
| test_capture.py | PC 프로토콜·저장·오류 처리 자동 시험 10개 |
| libraries/Arducam_Mega_3.0.0_minimal.zip | 현재 설치된 SDK에서 src, library.properties, 라이선스만 추린 설치용 ZIP |
| photos/*.jpg | 현재 작업 폴더에 있던 JPEG 4장. 생성 경위는 사용자 확인 필요 |
| VALIDATION.txt | 인수인계 작성 시 다시 실행한 검증 결과 |

라이브러리 원본 전체 ZIP은 약 29.6MB여서 이전 전달이 20MB 제한에 걸렸다. 이번에는 예제/GUI/기타 플랫폼 자료를 제외한 최소 빌드 소스만 포함했다. MIT 라이선스도 포함했다. Arduino 보드 코어와 Python 자체는 별도 설치한다.

## 6. 촬영 펌웨어 동작

- `Serial.begin(115200)`. PC의 P/C 명령이 올 때까지 카메라 초기화는 미룬다.
- CS=D10. SPI 1MHz, MSBFIRST, MODE0을 초기화/촬영/FIFO 읽기 각각 명시한다.
- `Arducam_Mega camera(CAMERA_CS)`는 전역 객체이며 SDK 생성자가 SPI.begin/CS 설정도 수행한다. 사용자 코드가 명령 처리 시 SPI.begin을 다시 호출한다. 이 전역 생성 시점은 향후 검토 후보이며 원인으로 확정하지 않았다.
- `lowPowerMode=0` 설정 후 `camera.begin()` 호출.
- 반환하면 sensor ID 출력 및 0x82/0x84/0x86인지 검사한 뒤 1초 대기, READY 송신.
- C 명령으로 QVGA 320×240 JPEG 촬영. 사진 전체를 Nano RAM에 넣지 않고 128바이트씩 전송한다.
- R 명령: QVGA RGB565로 찍어 가운데 240×240을 8비트 RGB 박스 평균으로 128×128로 줄인 뒤 Pillow "L" 공식으로 흑백 변환해 16,384바이트로 보낸다 — 모델 입력(MobileNetV1 α0.25·128, 흑백을 3채널로 복사), 비율 유지. 적외선 조명 촬영 전제(2026-11-25 흑백·128 전환, PC 전처리와 평균 차이 1.7~2.6). 센서의 96×96·128×128·320×320 모드는 4:3 전체를 눌러 넣어서 쓰지 않는다(2026-11-24 실측). 해상도·형식 전환 직후 첫 장은 이전 설정으로 나올 수 있어 전환 시 한 장을 버린다. FIFO는 SDK readBuff(바이트 단위) 대신 readFifo()의 블록 전송(4MHz)으로 읽는다(R 판독 약 5s→0.5s). PC: `capture.py --gray`.
- I 명령(2026-11-26): R과 같은 128×128 흑백을 모델 입력 텐서(1채널) 자리에 바로 만들어 먼저 FRAME으로 보낸 뒤, `pixel/127.5−1`을 int8로 양자화(lrintf, 짝수 반올림)하고 TFLite Micro(Chirale_TensorFLowLite 2.0.0)로 추론 → `RESULT <label> <target> <non_target> <ms> <arena> <입력합>`. 모델 `model_data.cpp` = runs/a025-128-synth-01 배포용(11-27 교체, 이전 kd-01 — 태그 `model-kd-01`)(정규화 층 없음, conv1을 흑백 1채널로 접음 — `train.deploy_model`). 실측: arena 125,556B(설정 128KB), 추론 1.3s(BLE 꺼짐)/2.1s(BLE 켜짐). 보드·PC 입력 비트 일치, 점수 차 ≤0.012, 분류 동일. PC: `capture.py --infer`. 주의: Arducam 헤더의 `#define Bool char` 때문에 TFLM 헤더를 먼저 include.
- BLE(2026-11-26, ArduinoBLE 2.1.1): 주변기기 이름 `RatTrap-Nano`, 서비스 `b4b64077-bf37-4822-ad6b-775bbddd369f`. Result `def84749-e8b0-4a99-9346-7d8c5a387aae`(read·notify). **11-27부터 팀 규칙 2바이트 `[action, species]`**: 빈 트랩 `FE 00`, 쥐 `01 01`, 쥐 아님 `00 02`, 실패(카메라·모델 오류) `FE FF`; 기준 명령 응답은 trigger 그대로 + 값(`B0`+기준 평균 밝기, `BF 00`, `B1`+1 갱신/0 유지). (11-26엔 8바이트 LE: uint16 seq, uint8 label 0~5, 점수, 추론 ms, 장수, 표 수 — 시간은 ESP32가 재므로 뺌.) Trigger `a09c821f-8dab-418e-99b7-1cfcb3621cce`(write, 값 = 촬영 장수 1~5, 그 외 → 3장 투표; 이미지는 안 보냄). USB 없이도 동작. PC 시험: `py -3.12 ble_test.py [횟수] [장수]`(bleak) — 1장 트리거→알림 약 3.2s, 3장 투표 약 9.4s.
- 여러 장 투표(2026-11-26): 연속 N장(기본 3)을 찍어 target 점수 **평균 ≥ 0.5**면 target_rodent. USB `V` → `VOTE <label> <평균> <장수> <target 표> <추론 ms 합> <각 장 점수…>`. 1장당 촬영 약 0.9s + 추론 약 2.2s. `I`(1장, 이미지 전송, RESULT 형식 그대로)는 검증용으로 유지. 메모리: 플래시 72%, 전역 RAM 204KB(77%). BLE.begin은 힙이 필요해 전역 RAM ~210KB 이상이면 실패(arena 156KB 3채널 모델 때 실패 → 1채널로 해결).
- 빈 트랩 거르기 + 자동 자르기(2026-11-26, 맥에서, ROADMAP 4-4): 기준(빈 트랩) 썸네일이 있으면 매 촬영 전에 QVGA 전체를 40×30 흑백 썸네일(8×8칸 평균)로 한 번 찍어 비교한다. 전체 밝기 차(offset)를 뺀 칸 차이 > 20인 칸 중 이웃도 바뀐 칸만 세어 **3칸 미만이면 empty**(추론 생략). 아니면 바뀐 칸 상자 + 여유 3칸을 정사각형으로(변 160~240 QVGA px, 128 이상이라 확대 없음) 잘라 **다시 찍어** 모델 입력으로 만든다 → 동물 있는 장은 촬영 1번 추가(약 +0.9s). 기준 없으면 예전처럼 가운데 240×240.
  - 명령: `B` 기준 저장(플래시 마지막 섹터, FlashIAP — 재시작 후에도 유지 확인), `X` 기준 삭제, `D` 진단(FRAME 1200B 썸네일 + `ROI <x> <y> <변> <바뀐칸> <최대차> <밝기보정>`). `I`는 `ROI …` 줄을 먼저 출력하고, empty여도 진단용으로 추론까지 한다(RESULT 라벨만 empty). `V`는 빈 장이 절반 넘으면 empty, 아니면 빈 장을 뺀 평균(빈 장 점수는 `E`). `P` 응답에 `BASELINE: set/none`.
  - PC: `capture.py --baseline / --clear-baseline / --diff`. 메모리: 플래시 73%, 전역 RAM 206,800B(78%, +2.4KB). 시그니처에 쓰는 타입(Roi, Label)은 `trap_types.h`에 둠(Arduino 자동 프로토타입이 .ino 안 타입보다 먼저 들어감).
  - 실측(실내 조명, 문 없는 철망 트랩): 빈 트랩 연속 6회 모두 empty(바뀐 칸 0, 최대차 2~18). **바깥(철망 너머) 물체가 조금만 움직여도 117칸 변화 → empty 실패** → 기준 재저장 필요. 해결 후보: 바닥 영역만 비교하는 마스크(문 단 최종 트랩에서 정함), 적외선 조명, 시야 면 가림. 휴대폰(생쥐)을 가까이 넣었을 때: 화면 절반을 가려 766칸 변화·밝기보정 −45 → 평균 보정이 큰 검은 물체에 끌려간 결함 → **밝기보정을 칸 차이의 중앙값으로 변경**(재측정 시 보정 0~7). 휴대폰이 화면 폭 전체를 차지하면 상자가 최대(240)라 가운데 자르기와 같아짐(그때 결과 target 0.941). 작은 물체로 자르기 효과 보드 시험은 아직 — 11-27 결정: 휴대폰 화면(빛·반사로 실제와 달라짐) 대신 인쇄해 오린 사진·인형으로, 트랩 조건이 갖춰진 뒤.
  - 배터리 단독 운용용 기준 재설정(2026-11-26):
    - **BLE**: Trigger에 `0xB0` 쓰기 = 지금 화면을 기준으로 저장(빈 트랩일 때!), `0xBF` = 기준 삭제. Result로 `B0`/`BF` 응답(11-26엔 label 3/4). 맥 실측: 저장 0.9s, 이후 빈 트랩 3장 투표 empty 2.5s(추론 생략, 예전 9.4s). PC: `ble_test.py baseline` / `clear`.
    - **대기 중 자동 갱신**: 마지막 명령·트리거 후 30분(`REFRESH_MS`, 처음엔 10분)마다 썸네일을 다시 찍어 empty면 기준으로 채택(RAM, 플래시는 6회=약 1시간마다). 바뀐 칸이 있으면 갱신 안 함(동물을 기준에 흡수하지 않기 위해) → 낮·밤처럼 **서서히** 변하는 것만 따라감. 트랩 이동·바깥 물체 이동 같은 **갑작스러운** 변화는 `0xB0`(나중엔 IMU 감지·ESP32 재설치 신호)으로. USB `F` = 지금 갱신(시험용), `P`에 갱신 횟수(채택/유지). 실측: 바깥 판이 움직인 상태 → 2회 모두 유지(305칸), BLE로 재저장 후 → 3회 모두 채택(최대차 2~7).
    - 남은 후보: ~~IMU로 트랩 이동 감지 후 자동 재저장(1번)~~ 11-27 구현, ESP32가 재설치·진입 센서 신호로 `0xB0`/갱신 허용(3번), 물리 버튼(4번 대안).
    - 배터리 절약(11-26): ① 명령·트리거·갱신이 끝날 때마다 카메라 `lowPowerOn()`. **SDK `lowPowerOff()`로 깨우면 촬영이 계속 실패**(FIFO 길이 이상, 1초 기다려도 같음) → 깨울 때는 `begin()` 재초기화(센서 리셋)로 대체. 그래서 명령마다 약 +1.5~2s: 갱신 1회 2.9s, USB 3장 투표 13.3s(예전 9.4s), BLE 1장 5.4~5.9s(예전 3.2s). 재초기화 뒤 결과 일정(갱신 5회 같은 값). ② `loop()`가 할 일 없을 때 `delay(20)`(mbed: CPU sleep), 전원 LED(`LED_PWR`) 끔 — 보드가 꺼진 것처럼 보이지만 정상. ③ 대기 갱신 10분 → **30분**, 플래시는 2회(약 1시간)마다.
    - ESP32 요청 때만 일하기(11-26 저녁, 사용자 결정 "BLE 유지 + 얕은 잠"): `AUTO_REFRESH = false`(Nano 자체 30분 갱신 끔) → ESP32가 Trigger `0xB1`로 갱신 요청(응답 `B1` + 1 갱신/0 유지; 11-26엔 label 5). (연결 간격 100~200ms 요청을 넣었다가, 허브가 일 있을 때만 연결하는 구조라 11-26 밤에 빼고 대신 `BLE.setAdvertisingInterval(320)`=200ms 광고.) `IDLE_POLL_MS` 20 → 100ms. USB `F`는 그대로(시험용).
    - 11-27 추가 절전: 광고 간격 200ms → **1022.5ms**(`setAdvertisingInterval(1636)`). 정확히 1000ms(1600)로 했더니 ESP32(스캔 주기 50ms·창 25ms)가 7번 모두 못 찾음 — 광고가 매번 스캔 창 밖 같은 위치에 떨어짐. 1022.5ms(Apple 권장 간격 중 하나)로 7/7. 대가: 찾기 0.6~3.2s·연결 1.0~3.2s로 늘어 진입 1회 9~12s(이전 7~9s). → 같은 날 **546.25ms**(`setAdvertisingInterval(874)`, Apple 권장 간격, 500ms는 50ms 배수라 피함)로 절충: 7/7, 찾기 0.28~2.5s·연결 0.63~1.76s.
    - 11-27 **IMU 이동 감지 재저장**(30분 갱신 대체, `imu_lsm9ds1.h`): 보드 IMU는 LSM9DS1(Rev1, I2C1 0x6B). 대기 중 1초마다 가속도계를 119Hz로 켜서 한 번 읽고 끔(약 20ms). 쉬던 값에서 0.08g(`MOVE_G`) 넘게 벗어나면 이동, 연속 값 차이 0.04g(`STILL_G`, 정지 잡음 최대 0.026g 실측) 안에서 15초(`SETTLE_MS`, 처음 30초) → 기준 다시 찍음(`setBaseline`, 플래시 기록). 마지막 판정이 target이면(쥐 잡고 있음) 또는 기준이 없으면 건너뜀. BLE 연결 중엔 안 봄. USB `M` = 현재 값(x y z, 쉬던 값과 거리, 상태), `P`에 재저장 횟수. 보드 시험: 옮김 → 30초 뒤 재저장·이후 4분 오작동 없음. 멈춘 뒤 기울기가 바뀐 때만 재저장하는 조건을 넣어 흔들기·들었다 놓기 모두 유지 확인했으나, 트랩은 늘 평평하게 내려놓아 의미 없다는 사용자 판단으로 뺌. 알려진 위험: 흔든 쥐가 15초 뒤에도 시야에 있으면 기준에 들어감(감수). DC/DC 변환기는 사용자 결정으로 켜지 않음(기본 LDO 유지). 센서 전원·I2C 풀업은 IMU를 쓸 예정이라 켜 둠.
    - **플래시 쓰기와 BLE 충돌(11-26 발견·수정)**: ESP32 연결 중 `0xB0`으로 플래시를 지우면 3번 중 1번꼴로 링크가 끊기고 이후 Nano가 광고를 영영 안 함(USB는 정상, 맥 스캔에도 안 보임). 플래시 지우기(~85ms) 동안 CPU가 멈추는데 BLE 링크 계층도 같은 CPU. 수정: 플래시 쓰기를 `flushFlash()`로 미룸 → 응답을 먼저 보내고 300ms 뒤 `BLE.disconnect()` + `stopAdvertise()` → 쓰기 → `advertise()`. ESP32 모듈이 자동 재연결(2~7s). `0xB0` 6/6 정상. 안전장치: 1분 넘게 연결이 없으면 `advertise()` 다시 호출(`bleWatchdog`). USB `B` 응답 문구는 `BASELINE saved mean N`(플래시는 직후 `FLASH: baseline written`).
    - ESP32 쪽 코드·기능 정리: `esp32/README.md`, 실보드 시험 결과 포함. 팀원 허브와 합친 것: `esp32/hub/`.
    - **판정 1장으로 변경(11-26 밤, 팀 결정)**: `DEFAULT_SHOTS` 3 → 1(Trigger 0·잘못된 값·USB `V`). 실측 1장 5.9~6.0초(USB·BLE 같음): 카메라 깨우기 ~1.5 + 썸네일 ~0.9 + 자른 영역 촬영 ~0.9 + 추론 ~2.2. Trigger 2~5는 여전히 평균 투표.
    - **ESP32가 연결돼 있으면 휴대폰으로 Nano에 접속 불가**(central 1개만). 운용 중 재설정은 휴대폰/Pi → ESP32 → `0xB0` 중계로 한다(ROADMAP 5-4). Nano 코드는 추가 불필요.
    - 실측(11-26 18:38~18:48, 휴대폰 생쥐 넣어 둔 채 방치): 대기 갱신 1회 실행 → 변화 있어 **유지**(의도대로 물체를 기준에 흡수 안 함). `P` 카운터 3 채택 / 3 유지(채택 3·유지 2는 `F` 시험).
  - 근거(PC, `pc_infer.py`): 휴대폰 화면 사진을 트랩 안에서 찍으면 전체 화면 추론은 빈 트랩 0.598·생쥐 0.539·참새 0.746(target)로 구분 못 함. 휴대폰 둘레를 넉넉히(128px 이미지의 ~100px) 자르면 생쥐 0.996 / 참새 0.199 / 빈 트랩 0.008로 모두 맞음. 동물만 딱 맞게(~38px, 3배 확대) 자르면 참새 0.945·빈 트랩 0.875로 틀림 → 최소 변 제한의 이유.
- 최대 이미지 길이 512KiB. checksum은 모든 바이트의 합 mod 2^32이며 CRC가 아니다.

USB 프로토콜:

```text
PC -> P
Board -> INIT: initializing camera...\r\n
Board -> SENSOR_ID: 0x84\r\n  (예시)
Board -> READY\r\n
PC -> C
Board -> CAPTURE: taking JPEG photo...\r\n
Board -> FRAME <N>\r\n
Board -> 정확히 N바이트 바이너리 JPEG
Board -> \nEND <십진수 체크섬>\r\n
```

사진 바이트에 줄바꿈/FRAME/END 문자열이 있어도 길이 기반으로 읽으므로 문제없다. Arducam Mega GUI와는 프로토콜이 다르므로 이 Python 수신기를 사용한다.

## 7. SDK 내부에서 확인한 점과 남은 한계

`src/Arducam/ArducamCamera.c`를 실제로 읽어 확인했다.

- cameraBegin: 센서 리셋 레지스터 0x07에 0x40 기록 → waitI2cIdle → sensor config 및 버전/주소 설정 사이 여러 번 waitI2cIdle.
- cameraWaitI2cIdle: `(readReg(0x44) & 0x03) == 0x02`가 될 때까지 **타임아웃 없는 while**.
- cameraSetCapture: CAP_DONE_MASK(0x04)가 될 때까지 **타임아웃 없는 while**.
- PC의 30초 타임아웃은 PC만 종료시키며 보드 내부 대기를 중단하지 못한다.
- SDK begin이 성공을 반환해도 원래는 알 수 없는 sensor ID를 명시적으로 거부하지 않아, 사용자 펌웨어에서 ID 검사를 추가했다. 다만 begin 자체가 멈추면 이 검사까지 도달하지 못한다.
- `writeAll`에 진행 시간 제한이 있지만, 하위 Serial.write 자체가 블록되는 경우까지 보장하는 하드 타임아웃은 아니다.
- ID 반복 읽기 성공은 촬영/내부 센서 리셋/모든 전원 조건의 성공을 증명하지 않는다.

## 8. 진단 펌웨어와 사용자 확인 결과

카메라 SDK를 호출하지 않고 SPI.h만 사용한다.
레지스터 읽기: CS low → 주소 & 0x7F 송신 → dummy 1바이트 → 실제 값 읽기 → CS high.

- ID 레지스터 0x40, 상태 레지스터 0x44.
- 100kHz와 1MHz에서 각각 5회 읽고 유효한 3MP ID가 반복되는지 확인.
- 시리얼 모니터 115200을 열면 자동 실행. D를 전송하면 반복.
- SPI ID 시험은 센서 리셋 쓰기나 촬영을 하지 않는 읽기 전용 시험이다.
- 사용자가 보고한 값: ID=0x84, STATE=0x22, **양쪽 속도 STABLE_3MP**.
- 마지막 RESULT는 한 속도 이상 성공하면 출력되므로, RESULT만으로 양쪽 성공을 단정하면 안 된다. 이번에는 사용자가 양쪽 STABLE임을 명시적으로 정정했다.

## 9. 지금까지의 오류 및 해석

1. P 송신 후 INIT 출력 → READY 없음 → PC 타임아웃.
   USB 수신과 명령 처리는 됐고, 카메라 초기화가 완료되지 않은 상태다. 사진 손상 오류가 아니다.
2. 한 차례 에이전트가 직접 포트를 열 때 DTR 설정에서 `OSError: [Errno 6] Device not configured`가 났고 그 직후 USB 포트가 목록에서 사라졌다. 사용자 쪽 재연결 원인/전원 원인은 미확정이다. 이를 쇼트로 단정하지 않았다.
3. 사용자가 진단 대신 capture.py를 재실행해 같은 INIT 타임아웃을 반복한 적이 있다. 진단은 .ino 업로드 후 Arduino 시리얼 모니터에서 실행하며 Python을 사용하지 않는다는 점을 분명히 안내할 것.
4. Python 첫 줄의 불필요한 숫자 4로 SyntaxError 발생. 제거 완료. 보드 재업로드와 무관한 PC 파일 문제였다.
5. 원인으로 SPI 속도를 의심했으나 양쪽 STABLE 보고 후 그 가설을 철회했다. 속도 탓으로 재단정하지 말 것.

## 10. 실행과 검증 방법

### 패키지 설치

Spyder가 쓰는 conda 환경에서:

```sh
python -m pip install -r requirements.txt
```

### Arduino

Arduino IDE 보드 관리자에서 Arduino Mbed OS Nano Boards를 설치한다.
스케치 → 라이브러리 포함하기 → .ZIP 라이브러리 추가에서
`libraries/Arducam_Mega_3.0.0_minimal.zip`을 선택한다. 내부 라이브러리 ZIP은 미리 풀지 않는다.
사진 시험은 camera_capture.ino 업로드, 진단은 camera_diagnostic.ino 업로드. 동시에 보드에서 실행되는 것은 마지막 업로드된 하나뿐이다.

### Spyder / CLI

사진 시험 시 Arduino 시리얼 모니터·플로터·다른 시리얼 앱을 닫고 spyder_capture.py를 F5로 실행한다.
PORT=None인 전달본은 목록에서 순번을 선택한다. 성공 시 photos에 새 JPG 저장 후 기본 뷰어로 연다.

```sh
python capture.py --show
python capture.py --port /dev/cu.usbmodem14101 --show
python -m unittest discover -s . -v
```

### 보드 컴파일 (Mac)

```sh
"/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli" compile --fqbn arduino:mbed_nano:nano33ble camera_capture
"/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli" compile --fqbn arduino:mbed_nano:nano33ble camera_diagnostic
```

## 11. Claude의 다음 작업 제안

1. 먼저 포함된 JPEG 4장이 실제 촬영 성공 결과인지, 지금도 READY 타임아웃이 재현되는지 확인한다. 성공했다면 과거 문제를 현재 미해결 장애로 고정하지 않는다.
2. 재현된다면 camera.begin 내부 단계별 로그와 **보드 측 제한 시간**을 추가해 정확한 대기 위치를 확인한다. 단순히 begin 앞뒤 millis를 비교하면 반환하지 않는 호출을 중단할 수 없다.
3. 원본 SDK와 변경본을 구분하고, 반복 대기를 제한했을 때 실패를 상위로 실제 전달하도록 설계한다. 타임아웃 후에도 초기화를 계속하고 READY를 출력하는 패치는 피한다.
4. 리셋 전/후 ID와 상태를 비교하고 실제 카메라 VCC를 부하 상태에서 측정할 필요를 판단한다. 배선, 리셋, 전원, SDK를 가설로 유지하고 증거 없이 하나로 단정하지 않는다.
5. 정상 촬영이 확인된 다음에만 AI 전처리/모델 배포/보드 간 통신으로 확장한다.

## 12. 공식 참고 자료

- https://github.com/ArduCAM/Arducam_Mega
- https://docs.arducam.com/Arduino-SPI-camera/MEGA-SPI/MEGA-Quick-Start-Guide/#hardware-connection
- https://docs.arducam.com/Arduino-SPI-camera/MEGA-SPI/MEGA-SPI-Camera/
- https://docs.arduino.cc/tutorials/nano-33-ble-sense/cheat-sheet

이 MD는 새로운 클로드 세션에 먼저 읽히고, 같은 폴더의 실제 코드를 함께 제공하면 된다. 보드 업로드나 실제 촬영 성공을 자동 시험 통과와 혼동하지 말 것.

## 13. 포함 JPEG 파일의 실제 검사 목록

(2026-11-26 정리: 아래 4장은 `photos/original_20261120/`으로 옮김.)

| 파일 | 크기 | 디코딩 결과 |
|---|---:|---|
| capture_1795166290063483000.jpg | 4540 bytes | JPEG 320×240 |
| capture_1795166454750047000.jpg | 7464 bytes | JPEG 320×240 |
| capture_1795166617748306000.jpg | 8156 bytes | JPEG 320×240 |
| capture_1795166663323531000.jpg | 3584 bytes | JPEG 320×240 |

## 11. 단계별 카메라 시험 (11-30, `camera_stage_test/`)

SDK 없이 SPI만으로 단계마다 시간 제한을 두고 시험한다. 업로드 후 시리얼(115200)에 `T`.
S1 ID 200회 읽기(100k/1M/4MHz) → SPI 배선. S2 센서 리셋 후 idle → 카메라 내부 센서 쪽. S3 형식·크기 설정. S4 촬영 3회(완료 비트, FIFO 길이). S5 FIFO 읽기(JPEG 시작·끝 표시).

11-30 결과(빵판 배선, 새 Nano, 같은 카메라, 2회 동일): S1 세 속도 모두 200/200, S2 846ms PASS, S3 PASS, **S4 모두 FAIL** — 완료 비트는 서지만 FIFO 길이가 0 또는 8,390,520(0x800778)으로 번갈아 나옴(JPEG·RGB565 모두). → SPI 배선과 카메라 제어부는 정상, **이미지 센서가 프레임 데이터를 FIFO에 넣지 못함**(카메라 전원 부족 또는 모듈 손상). 같은 날 앞서 Nano USB가 사라지는 합선 의심 사건이 있었다.

## 12. 자동 자르기: 가장 큰 덩어리만 (11-30)

빵판 + 새 Nano, 사람 없는 장면에서 정면을 보는 쥐 모형이 또렷이 찍혔는데 보드 판정 `non_target`(쥐 0.03). 같은 사진을 PC에서 같은 모델로 잘라 넣으면: 쥐 주변만 꽉 맞게 0.85 / 160px 정사각형 0.61 / 더 넓게 0.46 / 화면 세로 전체(보드가 한 것) 0.04. → 모델보다 **자르기 범위**가 문제.

- 원인: 옛 방식은 바뀐 칸 **전부**를 감싸는 상자를 잘랐다. 바뀐 칸이 화면 위아래로 퍼지면(철망 너머 바깥, 조명) 상자가 세로 전체(240px)가 된다.
- 변경(`findChange`): 남긴 칸(이웃도 바뀐 칸)을 4방향으로 이어진 덩어리로 묶고, **칸별 차이 합이 가장 큰 덩어리** 주변만 자른다(여유 3칸, 160~240px 그대로). empty 판정(`changed`)은 전체 칸 수 그대로. RAM +2.4KB(80%), 플래시 73%.
- 보드 시험: 판정 2회 `target_rodent` 0.65·0.64. 다만 그때 트랩 뒤에 사람이 있어 바뀐 칸 약 750개가 한 덩어리로 이어져 자르기는 여전히 세로 전체 → **새 자르기의 효과는 아직 보드로 확인 못 함**.
- PC 재현(기준 사진 직후 JPEG와 쥐 사진 JPEG로 같은 계산): 옛 방식 ROI 44 0 240(보드 48 0 240과 일치), 새 방식 8 16 224 — 쥐 덩어리가 바로 앞 바닥 쪽 띠(아래 25~29행, 트랩 앞쪽 막대·바닥 그림자)와 이어져 여전히 넓음, 쥐 0.05. 남은 대책 후보: 바닥 마스크(아래 몇 행 제외), 덩어리 크기 상한, 덩어리 안에서 차이 큰 칸 중심으로 자르기.
- **바닥 마스크 추가(`FLOOR_SKIP_ROWS = 3`)**: 맨 아래 3행(QVGA 24px)은 자르기 덩어리 선택에서 뺀다(empty 판정에는 그대로 포함, 바닥 행만 바뀌었으면 그 칸들 둘레로 자름). PC 재현: 0행 → 쥐 0.05, **3행 → 160px로 쥐 주변을 잘라 0.59**, 4~5행 → 0.49. 보드 업로드 후 판정 1회는 왼쪽에 사람이 크게 찍혀(바뀐 칸 512) 세로 전체 자르기, 쥐 0.07 → 사람 없는 장면에서 다시 확인 필요.
