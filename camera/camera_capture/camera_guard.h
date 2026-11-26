#pragma once
#include <Arduino.h>
#include <Arducam_Mega.h>

// Arducam_Mega 3.0.0 waits forever in waitI2cIdle and setCapture.
// Bound both by overriding this instance's operation table; the SDK is unmodified.
namespace camera_guard {

const unsigned long IDLE_TIMEOUT_MS = 5000;
const unsigned long CAPTURE_TIMEOUT_MS = 10000;
const uint8_t REG_STATE = 0x44;  // Also the SDK's trigger register.
const uint8_t IDLE_MASK = 0x03;
const uint8_t IDLE_VALUE = 0x02;
const uint8_t CAPTURE_DONE = 0x04;

const CameraOperations* sdk = nullptr;
CameraOperations guarded;
const char* operation = "";
const char* failedWait = nullptr;
uint8_t waitStep = 0;
uint8_t lastState = 0;

bool waitFor(ArducamCamera* cam, uint8_t mask, uint8_t expected, unsigned long limit) {
  const unsigned long started = millis();
  for (;;) {
    lastState = sdk->readReg(cam, REG_STATE);
    if ((lastState & mask) == expected) return true;
    if (millis() - started >= limit) return false;
  }
}

void waitIdle(ArducamCamera* cam) {
  if (failedWait) return;
  ++waitStep;
  if (!waitFor(cam, IDLE_MASK, IDLE_VALUE, IDLE_TIMEOUT_MS)) failedWait = "idle";
}

// The SDK keeps going after a wait returns, so drop its writes once one has failed.
void writeReg(ArducamCamera* cam, uint8_t address, uint8_t value) {
  if (!failedWait) sdk->writeReg(cam, address, value);
}

void setCapture(ArducamCamera* cam) {
  cam->receivedLength = cam->totalLength = 0;
  if (failedWait) return;
  sdk->clearFifoFlag(cam);
  sdk->startCapture(cam);
  if (!waitFor(cam, CAPTURE_DONE, CAPTURE_DONE, CAPTURE_TIMEOUT_MS)) {
    failedWait = "capture_done";
    return;
  }
  cam->receivedLength = cam->totalLength = sdk->readFifoLength(cam);
  cam->burstFirstFlag = 0;
}

void install(ArducamCamera* cam) {
  sdk = cam->arducamCameraOp;
  guarded = *sdk;
  guarded.waitI2cIdle = waitIdle;
  guarded.writeReg = writeReg;
  guarded.setCapture = setCapture;
  cam->arducamCameraOp = &guarded;
}

void start(const char* name) {
  operation = name;
  failedWait = nullptr;
  waitStep = 0;
}

// begin() resets the sensor, but the SDK keeps its cached format and resolution.
void forgetSettings(ArducamCamera* cam) {
  cam->currentPixelFormat = CAM_IMAGE_PIX_FMT_NONE;
  cam->currentPictureMode = CAM_IMAGE_MODE_NONE;
}

bool failed() { return failedWait != nullptr; }

// init steps: 1 reset, 2 sensor ID, 3 year, 4 month, 5 day, 6 FPGA, 7 device address.
// capture steps: idle waits after format/resolution writes (0 = none were needed).
void report() {
  Serial.print("ERROR: timeout op=");
  Serial.print(operation);
  Serial.print(" wait=");
  Serial.print(failedWait);
  Serial.print(" step=");
  Serial.print(waitStep);
  Serial.print(" state=0x");
  Serial.println(lastState, HEX);
}

}  // namespace camera_guard
