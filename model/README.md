# 도심 건물용 쥐 분류 실험

Arduino Nano 33 BLE Sense Lite + Arducam Mega 3MP SPI M12 NoIR에서 사용할
경량 이미지 분류 모델을 준비하는 프로젝트입니다.

현재는 **데이터 준비 → 전이학습 → 선택적 fine-tuning → INT8 변환 → PC 추론**까지의
코드를 제공합니다. 실제 쥐 인식 정확도, Nano의 전체 RAM 사용량, BLE 및 포획 장치 연동은
아직 검증하지 않았습니다. 합성 사진으로 실행한 시험 결과는 생물 분류 성능을 의미하지 않습니다.

## 모델과 분류

- 모델: Keras ImageNet 사전학습 MobileNetV1, alpha=0.25, 128×128 (흑백을 3채널로 복사).
  2026-11-25 비교에서 alpha=0.1·96은 학습 정확도도 ~71%인 과소적합이라 교체했습니다.
- `target_rodent`: 시궁쥐(*Rattus norvegicus*), 곰쥐(*Rattus tanezumi*), 생쥐(*Mus musculus*).
- `non_target`: 설치 장소에서 유입될 수 있는 비대상 동물.
- 빈 트랩은 학습 분류가 아닙니다. 촬영은 동물 감지 시에만 하고, 오작동으로 찍힌 빈 사진은
  보드에서 설치 시 저장한 기준 빈 사진과 비교해 걸러냅니다(2026-11-25 결정).
- 판단 불가는 학습 분류가 아닙니다. 추후 검증 데이터로 결정한 기준과 연속 촬영 결과를
  이용해 별도 처리합니다. 현재 코드는 분류 점수만 출력하며 장치를 작동시키지 않습니다.

`config.json`에 기록한 Keras 공식 가중치(`mobilenet_2_5_128_tf_no_top.h5`)를 불러옵니다.
가중치 SHA-256을 검증하며, 실패해도 무작위 초기화로 학습을 진행하지 않습니다.

## 설치와 빠른 순서

Windows Python 3.12에서 실행합니다. 이 작업에서 `.venv`를 준비했습니다.
다른 PC에서는 다음과 같이 설치하세요.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

실제 데이터가 준비된 뒤 실행할 순서입니다.

```powershell
.\.venv\Scripts\python.exe scripts\prepare_dataset.py
.\.venv\Scripts\python.exe scripts\train.py --epochs 20 --output runs\baseline-01
```

fine-tuning은 첫 기준 모델을 확인한 후 별도 실험으로 실행합니다.

```powershell
.\.venv\Scripts\python.exe scripts\train.py --epochs 20 --finetune-epochs 10 --output runs\finetune-01
```

권장 학습(2026-11-26): PC 전용 큰 선생 모델(EfficientNetB0, 224×224, 같은 흑백 전처리)을 먼저
학습하고, 그 예측을 Nano용 학생 모델이 따라 배우게 합니다(지식 증류). 보드 모델 크기는 그대로입니다.

```powershell
.\.venv\Scripts\python.exe scripts\train_teacher.py --output runs\teacher-01
.\.venv\Scripts\python.exe scripts\train.py --epochs 20 --finetune-epochs 80 --finetune-layers 0 --finetune-lr 1e-4 --patience 10 --teacher runs\teacher-01 --output runs\kd-01
```

선생은 학습 분할 예측만 넘기며 검증·시험 라벨은 쓰지 않습니다. 데이터 분할이 바뀌면 선생도 다시 학습해야 합니다.

첫 단계는 마지막 분류층만 학습합니다. 두 번째 단계는 특징 추출기 뒤쪽 20개 층 중
BatchNorm을 제외한 층을 작은 학습률로 조정합니다. 검증 손실이 가장 낮은 가중치를 채택합니다.
학습은 PC에서 하고, 보드에서는 추론만 수행합니다.

## 데이터를 넣는 방법

아래와 같이 **분류 / 독립 촬영 그룹 / 이미지** 순서로 넣으세요.

```text
data/raw/
  target_rodent/
    trapA_20261123_session01/
      rat_001.jpg
      rat_002.jpg
    inat_123456/
      licensed_photo.jpg
  non_target/
    trapA_20261123_session02/
      animal_001.jpg
```

- 같은 촬영 세션이나 같은 개체의 연속 사진에는 같은 그룹명을 쓰세요.
- 같은 세션에서 서로 다른 분류를 찍었다면 분류 폴더가 달라도 같은 그룹명을 유지하세요.
- 같은 개체를 여러 세션에서 촬영했다면 같은 그룹으로 묶는 것이 좋습니다.
- iNaturalist의 같은 관찰 기록 사진은 모두 `inat_관찰ID` 하나로 묶으세요.
- 각 분류에 최소 3개 독립 그룹이 있어야 분할 코드가 동작합니다. 이는 형식상 최소치이며
  신뢰할 수 있는 모델에 충분한 데이터라는 의미는 아닙니다.
- 주간/야간 IR, 다른 자세, 어린 개체, 가림, 조명 변화가 포함되게 수집하세요.
- 빈 트랩 사진만으로 비대상 동물 분류를 대체할 수 없습니다.

`prepare_dataset.py`는 원본을 옮기거나 수정하지 않고 `data/processed/manifest.csv`에
학습/검증/시험 분할을 기록합니다. 목표 비율은 70/15/15이며 그룹을 보존하므로 정확히
일치하지 않을 수 있습니다. 전체 픽셀이 같은 중복 사진, 누락 분류, 잘못된 ROI를 거부합니다.
메타데이터만 다른 동일 사진도 중복으로 검출합니다. 비슷한 사진의 자동 중복 제거 기능은 없습니다.

분할 후 원본이 바뀌면 학습을 중단합니다. 시험 자료를 학습에 재사용하려면 새 실험으로
취급하고 별도의 시험 자료를 다시 남기세요. `--force`는 분할을 덮어쓰므로 실험 시작 전에만 사용하세요.

## 공개 쥐 사진 수집

```powershell
# 다운로드 없이 종별 1개 후보의 메타데이터만 확인
.\.venv\Scripts\python.exe scripts\collect_inaturalist.py --limit 1 --dry-run

# 종별 최대 30개의 서로 다른 관찰 기록에서 한 장씩 수집
.\.venv\Scripts\python.exe scripts\collect_inaturalist.py --limit 30
```

사진은 `data/inbox/target_rodent/inat_관찰ID/`에 들어갑니다. Research Grade,
야생 관찰, 사진 라이선스 CC0/CC BY를 필터링하고 출처·저작자·라이선스를 JSON에 보존합니다.
이는 학습 데이터 확정이 아니라 **검수할 후보 수집**입니다. API 접근 또는 데이터 부족 시
목표 개수보다 적게 모일 수 있습니다.

살아 있는 해당 동물이 충분히 보이는지, 표본/사체/실험용 흰쥐/다른 동물 중심 사진인지,
중복 관찰인지 확인하고 적합한 사진만 그룹 폴더째 `data/raw/target_rodent/`로 복사하세요.
JSON 출처 파일도 함께 보존하세요. 실제 트랩/NoIR 사진으로 최종 성능을 확인해야 합니다.

- [iNaturalist 공개 이미지](https://registry.opendata.aws/inaturalist-open-data/)
- [공식 사진 다운로드 안내](https://help.inaturalist.org/en/support/solutions/articles/151000223300-how-i-download-inaturalist-photos-to-use-for-research-)
- [국내 곰쥐 학명 확인](https://www.nibr.go.kr/aiibook/access/ecatalogt.jsp?Dir=21&callmode=admin&catimage=&eclang=ko&start=190&um=s)
- [카메라트랩 보조 자료 LILA](https://lila.science/datasets/nz-trailcams): `rat`/`mouse` 통합 라벨이며 세 종 구분 자료는 아닙니다.

## 전처리와 보드 연결 규약

1. EXIF 방향을 반영하고 RGB 채널 순서로 변환합니다.
2. `config.json`의 `roi`가 있으면 원본 픽셀 좌표 `[left, top, right, bottom]`로 자릅니다.
3. 가운데 정사각형으로 자른 뒤 BOX(평균) 축소로 128×128을 만들고, Pillow "L"로 흑백 변환해 3채널에 복사합니다.
   보드(`camera_capture.ino`의 `R`)도 QVGA 가운데 240×240을 같은 방식으로 128×128 흑백으로 줄입니다.
4. 학습용 Keras 모델은 0~255 픽셀을 받고 내부에서 `pixel / 127.5 - 1`로 정규화합니다. INT8 모델은 Nano RAM을 아끼려고
   이 정규화 층을 빼고, 같은 값인 3채널 대신 흑백 1채널을 받도록(conv1 가중치를 채널 방향으로 합침) 내보내므로, 입력 양자화 때 `pixel / 127.5 - 1`을 먼저 계산합니다(`train.deploy_model`, 재내보내기는 `export_int8.py`).
5. 정수 입력은 `model_manifest.json`의 scale/zero point를 사용합니다. 보드에서 정규화를
   다시 적용하지 마세요. 입력은 JPEG 파일 바이트가 아니라 **디코딩된 RGB 픽셀**입니다.

학습 사진과 보드에서 자르는 위치/색상/여백/리사이즈가 일치해야 합니다. 카메라 해상도를
바꾸면 ROI 좌표도 확인하세요. NoIR 카메라의 IR 조명, 가까운 거리 초점은 실제 사진으로 확인하세요.

## 결과와 평가

각 `runs/실험명/`에 다음 파일을 저장합니다.

| 파일 | 용도 |
|---|---|
| `model.keras`, `best.weights.h5` | 학습 모델과 최적 가중치 |
| `model_int8.tflite` | 전체 INT8 추론 모델 |
| `model_data.h`, `model_data.cpp` | Arduino/C++에 포함할 16바이트 정렬 배열 |
| `model_manifest.json`, `labels.txt` | 입력/출력 양자화, 분류 순서, 해시, 전처리 |
| `validation_metrics.json` | float와 INT8의 검증 혼동행렬·분류별 precision/recall |
| `config.json`, `training_settings.json`, `history.json` | 실험 설정과 학습 이력 |
| `manifest.csv`, `dataset.json` | 해당 실험의 고정된 데이터 분할 사본 |

대표 양자화 데이터는 학습 분할에서만 선정하고 각 분류를 포함합니다.
학습 명령은 시험 분할의 성능을 계산하지 않습니다. 원본 변경 여부 확인에는 모든 분할의
해시를 사용합니다. 모델/설정 선택을 마쳤을 때만 다음 명령으로 시험 결과를 확인하세요.

```powershell
.\.venv\Scripts\python.exe scripts\evaluate.py --run runs\baseline-01 --split test
.\.venv\Scripts\python.exe scripts\predict.py --run runs\baseline-01 --image 'C:\사진폴더\trap.jpg'
```

모델 점수는 보정된 실제 확률이 아닙니다. 비대상 동물을 포획 대상으로 오인한 비율과
대상 쥐를 놓친 비율을 따로 평가하세요. 미지의 동물을 모두 걸러낸다고 가정하지 마세요.

PC의 TFLite 실행 성공이나 `.tflite` 파일 크기만으로 Nano 실행 가능 여부를 확정할 수 없습니다.
보드에서는 TFLite Micro의 필요한 연산자, tensor arena, 카메라 버퍼, BLE와 스택을 합친 RAM,
추론 시간 및 전처리 일치를 검증해야 합니다. 촬영 코드가 확보되면 그 코드에 맞춰 통합합니다.

## 개발 점검

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
.\.venv\Scripts\python.exe tests\smoke_pipeline.py
```

smoke 점검은 격리된 `runs/smoke-.../`에 합성 이미지를 만들고 실제 사전학습 가중치 로드,
분류층 학습, fine-tuning, INT8 변환, 단일 추론 및 평가의 실행 경로를 확인합니다.
결과에는 `synthetic_only: true`가 기록됩니다. 쥐 분류 모델로 사용하지 마세요.

현재 PC에서 데이터 검사 7개와 합성 데이터의 전체 실행 경로를 통과했습니다.
2026-11-25 실데이터(`data/raw/`: 쥐 527·비대상 552, iNaturalist + NZ Trailcams 잘라낸 사진) 학습
`runs/a025-128-01`: 검증 float 76.8%, INT8 73.8%, INT8 303,552바이트. 시험 분할은 아직 평가하지 않았습니다.
