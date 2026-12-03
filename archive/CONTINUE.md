# 노트북(Intel Mac)에서 이어하기

2026-11-26 데스크톱 기준. Claude의 메모는 이 PC에만 있으므로, 노트북에서는 이 문서가 그 역할을 합니다.

## 1. 옮겨야 할 것

| 무엇 | 위치(데스크톱) | 옮기는 방법 |
|---|---|---|
| 보드 작업 키트 | `D:\study\2026_2_final_exam\IoT\project\`의 문서·펌웨어·PC 보드 도구 + Arduino 라이브러리 3개 | OneDrive 모델 프로젝트 `transfer/IoT_board_kit_20261126.zip`에 넣어 둠(사진·검수 시트·데이터셋 제외). 노트북에서 원하는 곳에 압축 해제 → `board_kit/` |
| 모델 프로젝트 | `C:\Users\vjhw2\OneDrive\문서\ChatGPT\IoT\` | OneDrive로 자동 동기화. 단 `.venv\`는 옮기지 말고 노트북에서 새로 만들 것 |
| NZ 원본 결과(선택) | `D:\IoT_lila\` (약 1GB) | NZ 사진을 **더 받을 때만** 필요. 다시 받을 수도 있음(README의 LILA 링크) |

- 학습에 쓰는 사진(`data/raw`)·분할(`data/processed`)·보드 모델(`runs/a025-128-synth-01`, 이전 `a025-128-kd-01`)은 모두 모델 프로젝트 안에 있습니다.
- 노트북의 사용자 이름이나 OneDrive 경로가 달라도 됩니다. `load_manifest`가 `data/raw`를 찾아 쓰고, 사진마다 해시로 같은 파일인지 검사합니다.
- OneDrive가 `.venv`(수 GB)를 동기화하지 않도록 제외하는 게 좋습니다. 노트북에서 만든 `.venv`도 마찬가지입니다.

## 2. 노트북 준비 — Intel Mac, macOS Ventura 13.7.8

### 역할 나누기
| 작업 | 맥 | 데스크톱(Windows) |
|---|---|---|
| 펌웨어 업로드, 촬영·보드 추론(`capture.py`), BLE 시험(`ble_test.py`) | ✅ | ✅ |
| 문서·로드맵, 검수 시트 확인 | ✅ | ✅ |
| 학습, INT8 변환(`model_data.cpp` 만들기), PC 평가 | ❌ TensorFlow 2.18은 Intel 맥용이 없음(2.16.2가 마지막) | ✅ 여기서만 |

재학습이 필요하면 데스크톱에서 하고, 새 `runs/<이름>/model_data.cpp`를 맥의 `camera/camera_capture/`로 복사해 업로드합니다(OneDrive로 넘어옴).

### 폴더
- 모델 프로젝트(OneDrive): 보통 `~/Library/CloudStorage/OneDrive-개인/문서/ChatGPT/IoT` — 아래 `<모델>`
- 보드 키트: `<모델>/transfer/IoT_board_kit_20261126.zip`을 풀면 나오는 `board_kit/` — 아래 `<카메라>` (맥에서도 풀리도록 `/` 경로로 만든 zip)
- OneDrive가 Windows용 `.venv`(수 GB)를 맥으로 받지 않도록 동기화에서 빼 두는 게 좋습니다(맥에선 쓸 수 없음).

### Python (보드 도구만)
```bash
brew install python@3.12        # 또는 python.org 설치본
python3.12 -m pip install -r "<카메라>/camera/requirements.txt"   # pyserial, Pillow, bleak
```

### Arduino (펌웨어 업로드)
1. Arduino IDE 2 맥용 설치(arduino-cli 포함) 또는 `brew install arduino-cli`
2. 보드 코어: **Arduino Mbed OS Nano Boards 4.6.0** (`arduino:mbed_nano`)
3. 라이브러리
   - 키트의 `<카메라>/camera/libraries/`에 3개가 모두 들어 있음: Arducam_Mega 3.0.0, Chirale_TensorFLowLite 2.0.0, ArduinoBLE 2.1.1 (zip)
   - IDE: 스케치 → 라이브러리 포함 → .ZIP 라이브러리 추가로 3개 각각 추가. CLI: zip을 풀어 `--libraries <폴더>`로 지정
   - 버전이 다르면(특히 Chirale 2.0.0) 컴파일·메모리가 달라질 수 있으니 이 zip을 쓸 것
4. 포트 확인과 업로드
```bash
arduino-cli board list          # 예: /dev/cu.usbmodem14101 (Windows의 COM6 자리)
arduino-cli compile -u -p /dev/cu.usbmodemXXXX --fqbn arduino:mbed_nano:nano33ble \
  --libraries <Arducam_Mega 압축 푼 폴더> "<카메라>/camera/camera_capture"
```
- 첫 컴파일은 TFLite·BLE 라이브러리 때문에 10분 넘게 걸립니다(Intel 맥은 더 걸릴 수 있음).
- 확인: `python3.12 "<카메라>/camera/capture.py" --port /dev/cu.usbmodemXXXX --infer` → `추론 결과: ...`
- BLE 시험: `python3.12 "<카메라>/camera/ble_test.py" 3 3`. 처음엔 터미널의 블루투스 권한 허용 필요(시스템 설정 → 개인정보 보호 및 보안 → 블루투스). 맥에선 장치 주소가 UUID로 보이지만 이름으로 찾으므로 그대로 동작합니다.

### 맥에서 바꿔 읽을 것
- 문서 속 `D:\…`, `C:\Users\…`, `COM6`, `.venv\Scripts\python.exe`는 데스크톱 기준입니다.

### 이 맥에서 실제로 맞춘 것 (2026-11-26, Claude)
- 키트 위치: `~/Downloads/board_kit` (= `<카메라>`), 보드 포트 `/dev/cu.usbmodem14101`
- Homebrew python@3.12는 PEP 668 때문에 `pip install -r`가 거부됨 → venv 사용: `~/.venvs/board_kit/bin/python` (3.12.16, requirements 설치됨). 위 명령의 `python3.12`는 이걸로 바꿔 읽을 것
- arduino-cli는 따로 설치하지 않고 IDE에 든 것을 씀: `"/Applications/Arduino IDE.app/Contents/Resources/app/lib/backend/resources/arduino-cli"`. 코어 mbed_nano 4.6.0, 라이브러리 3개는 `~/Documents/Arduino/libraries`에 설치되어 있어 `--libraries` 없이 컴파일됨
- BLE 시험은 Claude 세션 안에서 실행하면 macOS가 프로세스를 죽임(Abort trap, 블루투스 권한 설명 없음). 터미널 앱에서 `camera/run_ble_test.command`를 더블클릭해 실행(결과는 `camera/ble_test_result.txt`). 터미널 블루투스 권한 허용됨, 3/3 성공 확인
- 맥에서도 보드 모델 추론은 PC로 가능: `~/.venvs/tflite`(TensorFlow 2.16.2, 인터프리터만) + `camera/pc_infer.py`. 학습·INT8 변환은 여전히 데스크톱
- 보드가 USB에서 몇 초마다 끊겼다 붙는 일이 여러 번 있었음(부트로더 0x005a ↔ 펌웨어 0x805a 반복 = 재시작 반복). 맥 재부팅·케이블 재연결로 회복. 원인 미확정(케이블/전원 의심). 포트 이름이 바뀌므로 `capture.py`는 `--port` 없이 실행(자동 선택)

### 2026-11-26 맥 작업 결과 요약
- 펌웨어 업로드, USB 촬영·추론·투표, BLE 모두 맥에서 동작 확인
- 철망 트랩 실험: 동물이 작게 찍히면 모델이 배경으로 판정(빈 트랩·참새도 target). 영역을 넉넉히 잘라 넣으면 맞음(PC 시험) → **재학습은 보류**, 빈 트랩 비교 + 자동 자르기(4-4)를 펌웨어에 구현. 자세한 것: `camera/HANDOFF.md` 6절 마지막 항목
- 배터리 운용 대비: BLE Trigger `0xB0`로 기준 재저장(트랩 옮긴 뒤), 대기 30분마다 서서히 변한 기준 자동 갱신 — 둘 다 보드 시험 완료. 배터리 절약 넣음(전원 LED 꺼짐이 정상, 명령마다 +1.5~2s)
- ESP32(Arduino Nano ESP32) 연동 완료·실보드 시험: 넘길 묶음 `esp32/`(README 먼저). Nano는 BLE 유지 + 얕은 잠, ESP32 요청(`0xB0` 저장·`0xB1` 갱신(11-27부터 허브는 안 씀)·`0xBF` 삭제·투표) 때만 일함
- 다음: (11-27 변경) 휴대폰 화면 대신 인쇄해 오린 사진이나 인형으로 트랩·적외선 조건에서 자르기·판정 시험 → 문 단 트랩에서 바닥 마스크

### 2026-11-27 데스크톱 작업 결과 요약
- 데스크톱 `D:\study\2026_2_final_exam\IoT\project`도 이 저장소에 연결(작업 전 `git pull`). ESP32 코어·DFU 드라이버 설치됨, ESP32 COM8·Nano COM6
- 허브 경유 기준 저장·갱신·삭제 시험 통과(`esp32/hub/CHANGES.md`)
- 절전: BLE 광고 200ms → 1022.5ms(정확히 1000ms는 ESP32가 못 찾음, 진입 9~12s로 느려짐) → **546.25ms**로 절충(50ms 배수 피함). 찾기 0.3~2.5s·연결 0.6~1.8s
- **30분 기준 갱신 제거 → IMU 이동 감지 재저장**: Nano가 대기 중 1초마다 LSM9DS1 가속도를 한 번 읽음(그 외엔 꺼 둠). 0.08g 넘게 바뀌면 이동, 0.04g 안에서 15초 멈추면 기준 다시 찍음. 쥐를 잡고 있을 때(마지막 판정 target)·기준 없을 때는 안 함. ESP32 허브는 원본처럼 재전송 때만 타이머. 기울기 조건은 시험 후 뺌(트랩은 늘 평평하게 내려놓음). 알려진 위험: 흔든 쥐가 15초 뒤에도 시야에 있으면 기준에 들어감(사용자 결정으로 감수)

### GPU (재학습이 필요할 때, 데스크톱)
- 데스크톱 RTX 3060 — "다음 재학습 때 WSL2 설치"로 정해 둔 상태. 없이 CPU로 해도 선생 약 25~30분, 학생 수 분.

## 3. 현재 상태 요약

| 단계 | 상태 |
|---|---|
| 카메라 촬영·전처리(가운데 240 → 128×128 흑백) | ✅ 보드·PC 일치 실측 |
| 데이터 | ✅ 쥐 1,219 / 비대상 1,310 (iNaturalist + NZ Trailcams), 그룹 분할 1,759/377/393 |
| 모델 | ✅ MobileNetV1 α0.25·128, 증류. **11-27 트랩 배경 합성으로 재학습한 `runs/a025-128-synth-01`을 보드에 올림**: 자연 시험 82.4%(쥐 놓침 22%), 트랩 합성 NZ 쥐 76~87%. 이전 `kd-01`(시험 77.4%)은 태그 `model-kd-01` |
| Nano 추론 | ✅ TFLite Micro, 배포용 1채널 그래프, arena 126KB, 추론 1.3~2.1초 |
| BLE | ✅ `RatTrap-Nano` Result notify / Trigger write, PC(bleak)로 시험 |
| 판정 장수 | ✅ 기본 1장(약 6초, 11-26 팀 결정). 2~5장 평균 투표도 가능 |
| ESP32 수신(5) | ⏸ ESP32 아직 없음 |
| 빈 트랩 거르기 + 자동 자르기(4-4) | 🔶 펌웨어 구현, 빈 트랩 empty 확인(11-26). 11-30 자르기 = 가장 큰 덩어리만(보드 효과 미확인). 동물 시험·바닥 마스크 남음 |
| 트랩 실사진(1-3b) | 🕒 문 단 트랩·적외선 조명 생긴 뒤 |
| 시험 분할 최종 평가 | ✅ (11-27, 1회 사용) INT8 **77.4%**(393장), 쥐 놓침 38%·비대상 오인 6.7%. 이제 시험 분할은 다시 튜닝에 쓰지 말 것 |

자세한 내용: [ROADMAP.md](ROADMAP.md), [METHODS.md](METHODS.md), [FILES.md](FILES.md), [camera/HANDOFF.md](camera/HANDOFF.md)

## 4. 지금까지 정한 것 (다시 묻지 않아도 되는 결정)
- 2분류(`target_rodent` / `non_target`), 빈 트랩은 학습 대신 보드에서 기준 사진 비교(+ 바뀐 영역 자동 자르기, 11-26)
- 재학습은 보류: 자르기로 해결되는지 보드 시험 후 결정(11-26)
- 적외선 조명 촬영 전제 → 흑백 학습, 가운데 자르기(눌러넣기 안 함), 초점 조절 안 함
- 비대상 종: 고양이·참새·비둘기·다람쥐(+NZ 고양이·새·족제비류·고슴도치), 등줄쥐 제외
- 사체·덫·손에 든 사진 제외, 외부 빈 화면 사진 안 씀
- 모델 α0.25·128 채택, 지식 증류 채택, LoRA는 해당 없음
- 파일 "정리"는 지우는 게 아니라 위치 정돈과 목록 작성(삭제는 물어보고)

## 5. 새 Claude 세션 시작 프롬프트 (복사해서 사용)
```
IoT 쥐 분류 트랩 프로젝트를 노트북(Intel Mac, macOS Ventura 13.7.8)에서 이어서 하려고 해.
<카메라>/CONTINUE.md 를 먼저 읽고, 필요하면 ROADMAP.md, METHODS.md, FILES.md, camera/HANDOFF.md 를 참고해.
모델 프로젝트는 <맥 OneDrive 경로>/문서/ChatGPT/IoT 에 있어. 이 맥에서는 학습을 못 하고(TensorFlow 2.18 미지원) 보드·BLE·문서 작업만 해.
노트북 환경 준비(2절)가 됐는지부터 확인해 줘. 답변은 한국어로.
```
