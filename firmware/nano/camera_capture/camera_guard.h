#pragma once
#include <Arduino.h>
#include <Arducam_Mega.h>

// Arducam_Mega 3.0.0의 waitI2cIdle과 setCapture는 응답이 없어도 계속 기다린다.
// 이 인스턴스의 동작 테이블만 바꿔 둘 다 시간 제한을 두고, SDK 소스는 그대로 둔다.
namespace camera_guard {

const unsigned long IDLE_TIMEOUT_MS = 5000;
const unsigned long CAPTURE_TIMEOUT_MS = 10000;
const uint8_t REG_STATE = 0x44;  // SDK의 트리거 레지스터와 같다.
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

// SDK는 대기가 끝나도 쓰기를 이어 가므로, 한 번 실패하면 그 뒤 쓰기는 버린다.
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

// begin()은 센서를 리셋하지만, SDK는 캐시된 포맷과 해상도를 유지한다.
void forgetSettings(ArducamCamera* cam) {
  cam->currentPixelFormat = CAM_IMAGE_PIX_FMT_NONE;
  cam->currentPictureMode = CAM_IMAGE_MODE_NONE;
}

bool failed() { return failedWait != nullptr; }

// 초기화 단계: 1 리셋, 2 센서 ID, 3 년, 4 월, 5 일, 6 FPGA, 7 장치 주소.
// 촬영 단계: 포맷이나 해상도를 쓴 뒤의 idle 대기. 0이면 그 쓰기가 필요 없었다.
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

}  // camera_guard
