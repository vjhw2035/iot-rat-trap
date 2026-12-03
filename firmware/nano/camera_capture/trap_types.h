#pragma once
#include <stdint.h>
// 함수 시그니처에 쓰는 타입은 여기에 둔다. 아두이노 빌더가 ino 위쪽에 프로토타입을 끼워 넣어서,
// ino 안에 타입을 두면 그 선언보다 프로토타입이 먼저 나온다.

// QVGA 픽셀 기준 정사각 크롭과, 그 영역을 고른 근거다.
struct Roi {
  uint16_t x, y, side;
  int16_t changed;   // 바뀐 썸네일 칸 수. -1이면 기준이 없어 검사를 끈 상태
  uint8_t maxDiff;   // 밝기 오프셋을 뺀 뒤 가장 큰 칸 차이
  int16_t offset;    // 현재 밝기에서 기준 밝기를 뺀 평균
};

enum Label : uint8_t {
  LABEL_TARGET = 0, LABEL_NON_TARGET = 1, LABEL_EMPTY = 2,
  LABEL_BASELINE_SET = 3, LABEL_BASELINE_CLEARED = 4,  // Trigger 0xB0, 0xBF에 대한 BLE 응답
  LABEL_BASELINE_REFRESHED = 5,                        // 0xB1 응답. 1이면 기준을 반영함
  LABEL_FAIL = 6,                                      // 판정 중 카메라나 모델 오류 (11-27)
};
