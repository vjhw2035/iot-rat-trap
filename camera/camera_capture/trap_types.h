#pragma once
#include <stdint.h>
// Types used in function signatures live here: the Arduino builder inserts auto-generated
// prototypes near the top of the .ino, before any type defined inside it.

// Square crop in QVGA pixels plus how it was chosen (ROADMAP 4-4).
struct Roi {
  uint16_t x, y, side;
  int16_t changed;   // changed thumbnail cells (-1: no baseline, check off)
  uint8_t maxDiff;   // largest cell difference after brightness offset
  int16_t offset;    // mean brightness difference current - baseline
};

enum Label : uint8_t {
  LABEL_TARGET = 0, LABEL_NON_TARGET = 1, LABEL_EMPTY = 2,
  LABEL_BASELINE_SET = 3, LABEL_BASELINE_CLEARED = 4,  // BLE replies to Trigger 0xB0 / 0xBF
  LABEL_BASELINE_REFRESHED = 5,                        // reply to 0xB1 (1 = adopted)
  LABEL_FAIL = 6,                                      // camera/model error during a decision (11-27)
};
