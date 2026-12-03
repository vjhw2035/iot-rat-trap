// Nano 33 BLE(Rev1) 내부 I2C(Wire1)의 LSM9DS1 가속도계다. 라이브러리 없이 레지스터를 직접 읽는다.
// 배터리를 아끼려고 평소에는 꺼 두고, 한 번 읽을 때만 켠다. 119Hz에서 약 20ms다.
// 자이로와 지자기는 리셋 직후의 전원 차단 상태로 둔다.
#pragma once
#include <Wire.h>

namespace imu {

const uint8_t ADDR = 0x6B, WHO_AM_I = 0x0F, WHO_AM_I_VALUE = 0x68;
const uint8_t CTRL_REG6_XL = 0x20, STATUS_REG = 0x27, OUT_X_L_XL = 0x28;
const uint8_t ODR_119HZ_2G = 0x60, POWER_DOWN = 0x00;
const float G_PER_LSB = 0.000061f;  // ±2g 풀스케일

inline bool writeReg(uint8_t reg, uint8_t value) {
  Wire1.beginTransmission(ADDR);
  Wire1.write(reg);
  Wire1.write(value);
  return Wire1.endTransmission() == 0;
}

inline bool readRegs(uint8_t reg, uint8_t* out, uint8_t n) {
  Wire1.beginTransmission(ADDR);
  Wire1.write(reg);
  if (Wire1.endTransmission(false) != 0) return false;
  if (Wire1.requestFrom(ADDR, n) != n) return false;
  for (uint8_t i = 0; i < n; ++i) out[i] = Wire1.read();
  return true;
}

inline bool begin() {
  Wire1.begin();
  uint8_t id = 0;
  return readRegs(WHO_AM_I, &id, 1) && id == WHO_AM_I_VALUE && writeReg(CTRL_REG6_XL, POWER_DOWN);
}

// 새 샘플(XLDA)을 기다린다. 약 50ms 안에 없으면 false.
inline bool waitSample() {
  for (uint8_t i = 0; i < 25; ++i) {
    uint8_t status = 0;
    if (readRegs(STATUS_REG, &status, 1) && (status & 0x01)) return true;
    delay(2);
  }
  return false;
}

// g 단위로 한 번 읽는다. 전원을 켠 직후 첫 샘플은 필터가 안정되기 전이라 버린다.
inline bool readAccel(float a[3]) {
  if (!writeReg(CTRL_REG6_XL, ODR_119HZ_2G)) return false;
  uint8_t raw[6];
  bool ok = waitSample() && readRegs(OUT_X_L_XL, raw, 6) && waitSample() && readRegs(OUT_X_L_XL, raw, 6);
  writeReg(CTRL_REG6_XL, POWER_DOWN);
  if (!ok) return false;
  for (uint8_t i = 0; i < 3; ++i) a[i] = (int16_t)(raw[2 * i] | (raw[2 * i + 1] << 8)) * G_PER_LSB;
  return true;
}

}  // imu
