# tools — 데이터 수집·검수·실험 보조 스크립트

2026-11-25~26 작업 중 임시 폴더에서 쓰던 스크립트를 보존한 것입니다. 정식 학습 경로(`scripts/`)와 달리
일회성 작업 기록이라, 경로·번호·판정이 스크립트 안에 고정돼 있습니다. 다시 쓸 때는 경로 인수를 확인하세요.
실행은 `.venv\Scripts\python.exe` 또는 `py -3.12 -I`(맥: `.venv/bin/python`).
모아보기 스크립트(`*sheets.py`)는 Windows 글꼴 `C:/Windows/Fonts/malgun.ttf`를 씁니다. 맥에서는 그 줄을
`/System/Library/Fonts/AppleSDGothicNeo.ttc`로 바꾸세요.

## data/ — 공개 데이터 받기와 모아보기
| 파일 | 하는 일 |
|---|---|
| `md_index.py` | NZ Trailcams MegaDetector 결과 JSON(약 950MB, `D:\IoT_lila\`)을 줄 단위로 읽어 "동물 한 마리만 또렷한" 사진 색인 CSV 생성 |
| `nz_sample.py` | (초기) NZ 원본 사진을 촬영지별로 소량 받기 → `data/inbox_nz/` |
| `nz_crop.py` | NZ 1차: 색인에서 촬영지·시간 간격을 두고 골라 동물 상자 중심 정사각형으로 잘라 받기 → `data/inbox_nz_crop/` |
| `nz_crop2.py` | NZ 2차: 1차와 겹치지 않게, 엄격한 자동 필터(신뢰도 0.85·상자 18%·밝기/대비)로 받기 → `data/inbox_nz_crop2/` |
| `sheets.py`, `new_sheets.py`, `nz_sheets.py`, `crop_sheets.py`, `nz_review_sheets.py` | 검수용 모아보기 이미지(번호·폴더명 표시, NZ는 모델 시점 흑백) 만들기 |

## review/ — 1차 판정 기록
| 파일 | 하는 일 |
|---|---|
| `review.py` | iNaturalist 1차 321장 판정(번호별 제외·보류 코드)을 검수 시트 CSV로 기록, 촬영자별 그룹 부여 |
| `review_new.py` | 추가 쥐 300장 판정을 시트에 이어 붙임 |
| `nz_review_write.py` | NZ 1차 1,359장 판정을 시트에 기록(label `nz_*`, 그룹 = 촬영지) |

검수 시트: `D:\study\2026_2_final_exam\IoT\project\photo_review\IoT_photo_review.csv`

## experiments/ — 모델 실험
| 파일 | 하는 일 |
|---|---|
| `compare_models.py` | 모델·입력 크기·증강·데이터 범위 비교(같은 분할·학습법). 예: `v1_0.25@128@basic@0@all`, 환경변수 `PATIENCE`, `FT_EPOCHS` |
| `distill.py` | 지식 증류 첫 실험(선생/학생). 정식 경로는 `scripts/train_teacher.py` + `train.py --teacher` |
| `by_source.py` | 한 run의 검증 INT8 정확도를 출처(iNat/NZ)·종별로 나눠 보고 오답 파일 목록 출력 |
