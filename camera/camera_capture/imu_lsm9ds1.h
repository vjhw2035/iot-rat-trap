// LSM9DS1 accelerometer on the Nano 33 BLE (Rev1) internal I2C bus (Wire1), without a library.
// Battery: the accelerometer stays powered down and is switched on only for one reading (~20 ms at 119 Hz).
// Gyro and magnetometer are left in their power-down reset state.
#pragma once
#include <Wire.h>

namespace imu {

const uint8_t ADDR = 0x6B, WHO_AM_I = 0x0F, WHO_AM_I_VALUE = 0x68;
const uint8_t CTRL_REG6_XL = 0x20, STATUS_REG = 0x27, OUT_X_L_XL = 0x28;
const uint8_t ODR_119HZ_2G = 0x60, POWER_DOWN = 0x00;
const float G_PER_LSB = 0.000061f;  // +-2 g full scale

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

// Waits for a new sample (XLDA). Returns false after ~50 ms without one.
inline bool waitSample() {
  for (uint8_t i = 0; i < 25; ++i) {
    uint8_t status = 0;
    if (readRegs(STATUS_REG, &status, 1) && (status & 0x01)) return true;
    delay(2);
  }
  return false;
}

// One reading in g. The first sample after power-up is discarded (filter settling).
inline bool readAccel(float a[3]) {
  if (!writeReg(CTRL_REG6_XL, ODR_119HZ_2G)) return false;
  uint8_t raw[6];
  bool ok = waitSample() && readRegs(OUT_X_L_XL, raw, 6) && waitSample() && readRegs(OUT_X_L_XL, raw, 6);
  writeReg(CTRL_REG6_XL, POWER_DOWN);
  if (!ok) return false;
  for (uint8_t i = 0; i < 3; ++i) a[i] = (int16_t)(raw[2 * i] | (raw[2 * i + 1] << 8)) * G_PER_LSB;
  return true;
}

}  // namespace imu
