#include <SPI.h>
// TFLite Micro를 먼저 넣는다. ArducamCamera.h가 Bool을 char로 정의해서 flatbuffers가 깨진다.
#include <Chirale_TensorFlowLite.h>
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/schema/schema_generated.h"
#include "model_data.h"  // runs/a025-128-synth-01 (11-27, 트랩 배경 합성. 이전 모델 tag model-kd-01). 배포본은 Rescaling 없이 흑백 1채널, 클래스는 target_rodent, non_target
#include <ArduinoBLE.h>
#include <Arducam_Mega.h>
#include "camera_guard.h"
#include "trap_types.h"
#include "imu_lsm9ds1.h"
#include "FlashIAP.h"  // 기준 썸네일은 전원이 꺼져도 플래시에 남긴다.

// Nano 33 BLE 배선: SCK=D13, MISO=D12, MOSI=D11, CS=D10.
// 카메라 VCC는 3.3V, GND는 GND다. 처음에는 밝은 곳에서 확인한다.
const int CAMERA_CS = 10;
Arducam_Mega camera(CAMERA_CS);
bool cameraReady = false;
CAM_IMAGE_MODE lastMode = CAM_IMAGE_MODE_NONE;
CAM_IMAGE_PIX_FMT lastFormat = CAM_IMAGE_PIX_FMT_NONE;
const uint32_t FIFO_SPI_HZ = 4000000;  // FIFO를 읽을 때만 4MHz고, 레지스터는 1MHz로 둔다.
const unsigned long IDLE_POLL_MS = 100;    // 쉴 때 loop()가 이만큼 잔다. mbed delay가 CPU를 재우고, 반응은 0.1초 이내로 늦어진다.

// target_rodent 점수가 이 값 이상이면 쥐다. 한 장일 때도, 여러 장 평균일 때도 같다.
constexpr float kRatScoreMin = 0.3f;

// TFLite Micro. 아레나 크기는 실측값이고, RESULT 마지막 칸에서 확인한다.
constexpr int kTensorArenaSize = 128 * 1024;  // 실측 125,556바이트 (흑백 1채널 배포 모델)
alignas(16) static uint8_t tensorArena[kTensorArenaSize];
const tflite::Model* model = nullptr;
tflite::MicroInterpreter* interpreter = nullptr;

bool initializeCamera() {
  if (cameraReady) return true;
  Serial.println("INIT: initializing camera...");
  Serial.flush();
  // 아두이노가 뜬 뒤에 SPI를 다시 연다. SDK 전역 생성자도 SPI.begin()을 호출해서,
  // 여기서는 보수적인 SPI 모드를 명시한다.
  SPI.begin();
  pinMode(CAMERA_CS, OUTPUT);
  digitalWrite(CAMERA_CS, HIGH);
  camera.getCameraInstance()->lowPowerMode = 0;
  camera_guard::forgetSettings(camera.getCameraInstance());
  lastMode = CAM_IMAGE_MODE_NONE;
  lastFormat = CAM_IMAGE_PIX_FMT_NONE;
  camera_guard::start("init");
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  CamStatus status = camera.begin();
  SPI.endTransaction();
  if (camera_guard::failed()) {
    camera_guard::report();
    return false;
  }
  if (status != CAM_ERR_SUCCESS) {
    Serial.println("ERROR: camera initialization failed");
    return false;
  }
  // SDK 3.0.0은 센서 ID를 못 알아도 SUCCESS를 돌려줄 수 있다.
  uint8_t sensorId = camera.getCameraInstance()->cameraId;
  Serial.print("SENSOR_ID: 0x");
  Serial.println(sensorId, HEX);
  if (sensorId != SENSOR_3MP && sensorId != SENSOR_3MP_1
      && sensorId != SENSOR_3MP_2) {
    Serial.println("ERROR: expected Mega 3MP camera; check model, SPI and power");
    return false;
  }
  delay(1000);
  cameraReady = true;
  return true;
}

bool writeAll(const uint8_t* data, size_t length) {
  size_t sent = 0;
  unsigned long lastProgress = millis();
  while (sent < length) {
    if (!Serial || millis() - lastProgress > 5000UL) return false;
    size_t count = Serial.write(data + sent, length - sent);
    if (count > 0) {
      sent += count;
      lastProgress = millis();
    }
  }
  return true;
}

// SDK readBuff와 같은 버스트인데, 바이트마다 SPI.transfer()를 부르지 않고 한 번에 받는다.
// SDK 아두이노 포트에는 블록 전송이 없다.
const uint8_t BURST_FIFO_READ = 0x3C;

bool readFifo(uint8_t* data, size_t length) {
  ArducamCamera* cam = camera.getCameraInstance();
  if (length > cam->receivedLength) return false;
  memset(data, 0, length);
  SPI.beginTransaction(SPISettings(FIFO_SPI_HZ, MSBFIRST, SPI_MODE0));
  digitalWrite(CAMERA_CS, LOW);
  SPI.transfer(BURST_FIFO_READ);
  if (cam->burstFirstFlag == 0) {
    cam->burstFirstFlag = 1;
    SPI.transfer(0x00);
  }
  SPI.transfer(data, length);
  digitalWrite(CAMERA_CS, HIGH);
  SPI.endTransaction();
  cam->receivedLength -= length;
  return true;
}

// 명령 사이에는 배터리를 아끼려고 카메라를 저전력으로 둔다. 센서 0x84(SENSOR_3MP_2)는 SDK가 센서 레지스터를 쓰고,
// 그 I2C 대기는 camera_guard가 시간을 제한한다. 깨우기에 실패하면 begin()으로 다시 초기화하고, 그때 센서도 리셋되며 깨어난다.
bool cameraAsleep = false;

void cameraSleep() {
  if (!cameraReady || cameraAsleep) return;
  camera_guard::start("sleep");
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  camera.lowPowerOn();
  SPI.endTransaction();
  if (camera_guard::failed()) {
    cameraReady = false;  // 다음 명령에서 다시 초기화한다.
    if (Serial) camera_guard::report();
    return;
  }
  cameraAsleep = true;
}

// 11-26 실기에서 SDK lowPowerOff() 뒤 1초를 더 쉬어도 촬영마다 FIFO 길이가 깨졌다.
// 그래서 깨우기는 begin()으로 센서를 리셋하는 전체 초기화로 하고, 명령마다 약 1.5초가 더 든다.
bool cameraWake() {
  if (!cameraAsleep) return true;
  cameraAsleep = false;
  cameraReady = false;
  return initializeCamera();
}

// FIFO 길이를 돌려준다. 오류를 찍은 뒤에는 0이다.
uint32_t takePhoto(CAM_IMAGE_MODE mode, CAM_IMAGE_PIX_FMT format) {
  if (!cameraWake()) return 0;
  Serial.println("CAPTURE: taking photo...");
  Serial.flush();
  camera_guard::start("capture");
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  CamStatus status = camera.takePicture(mode, format);
  // 해상도나 포맷을 바꾸면 한 프레임 늦게 반영되는 걸 실기에서 봐서, 바꾼 직후 첫 프레임은 버린다.
  if ((mode != lastMode || format != lastFormat) && status == CAM_ERR_SUCCESS
      && !camera_guard::failed()) {
    status = camera.takePicture(mode, format);
  }
  SPI.endTransaction();
  lastMode = mode;
  lastFormat = format;
  if (camera_guard::failed()) {
    cameraReady = false;
    camera_guard::report();
    return 0;
  }
  if (status != CAM_ERR_SUCCESS) {
    Serial.println("ERROR: capture failed");
    return 0;
  }
  uint32_t length = camera.getTotalLength();
  if (length == 0 || length > 512UL * 1024UL) {
    Serial.println("ERROR: invalid image size; check wiring and power");
    return 0;
  }
  return length;
}

// 프레임은 "FRAME <n>", 이어서 n바이트, 마지막에 "\nEND <바이트 합>"이다.
void endFrame(uint32_t checksum) {
  Serial.print("\nEND ");
  Serial.println(checksum);
  Serial.flush();
}

// 'C': 보거나 데이터셋으로 쓸 QVGA JPEG를 그대로 흘려 보낸다.
void sendJpeg() {
  uint32_t length = takePhoto(CAM_IMAGE_MODE_QVGA, CAM_IMAGE_PIX_FMT_JPG);
  if (length == 0) return;
  Serial.print("FRAME ");
  Serial.println(length);
  uint8_t buffer[128];
  uint32_t checksum = 0;
  while (length > 0) {
    size_t count = length > sizeof(buffer) ? sizeof(buffer) : length;
    if (!readFifo(buffer, count)) {
      Serial.println("\nERROR: camera data read failed");
      return;
    }
    for (size_t i = 0; i < count; ++i) checksum += buffer[i];
    if (!writeAll(buffer, count)) return;
    length -= count;
  }
  endFrame(checksum);
}

// 모델 입력은 QVGA RGB565에서 정사각형을 자른 것이다. 기본은 가운데 240x240이다.
// 칸 평균으로 128x128 8비트 RGB를 만든 뒤 Pillow "L" 휘도로 128x128 흑백을 만든다. common.py load_image와 같아야 한다.
const uint16_t SRC_W = 320, SRC_H = 240, CROP = 240, CROP_X = (SRC_W - CROP) / 2;
const uint16_t OUT = 128;
const uint32_t IMAGE_BYTES = OUT * OUT;
// 흑백 이미지는 별도 버퍼 없이 모델의 1채널 입력 텐서에 바로 넣는다.
uint8_t* modelImage = nullptr;
bool initializeModel();
static uint8_t frameRow[SRC_W * 2];  // RGB565 한 줄. 프레임은 통째로 저장하지 않고 흘려 보낸다.

const Roi CENTER_ROI = {CROP_X, 0, CROP, -1, 0, 0};

bool startRgbFrame() {
  uint32_t length = takePhoto(CAM_IMAGE_MODE_QVGA, CAM_IMAGE_PIX_FMT_RGB565);
  if (length == 0) return false;
  if (length != (uint32_t)SRC_W * SRC_H * 2) {
    Serial.println("ERROR: unexpected RGB565 frame size");
    return false;
  }
  return true;
}

bool readRow() {
  if (readFifo(frameRow, sizeof(frameRow))) return true;
  Serial.println("ERROR: camera data read failed");
  return false;
}

bool captureModelInput(const Roi& roi) {
  if (!initializeModel() || !startRgbFrame()) return false;
  uint16_t sum[OUT][3] = {};
  uint8_t count[OUT] = {};
  uint16_t outY = 0;
  const uint16_t side = roi.side;
  for (uint16_t y = 0; y < SRC_H; ++y) {
    if (!readRow()) return false;
    if (y < roi.y || y >= roi.y + side) continue;
    for (uint16_t x = 0; x < side; ++x) {
      const uint8_t* p = frameRow + (roi.x + x) * 2;
      uint16_t v = (p[0] << 8) | p[1];
      uint8_t r = v >> 11, g = (v >> 5) & 0x3F, b = v & 0x1F;
      uint8_t ox = x * OUT / side;
      sum[ox][0] += (r << 3) | (r >> 2);  // 디코드된 사진처럼 8비트로 늘린다.
      sum[ox][1] += (g << 2) | (g >> 4);
      sum[ox][2] += (b << 3) | (b >> 2);
      ++count[ox];
    }
    uint16_t sy = y - roi.y;
    if ((sy + 1) * OUT / side == sy * OUT / side) continue;  // 출력 한 줄이 아직 안 찼다.
    for (uint8_t ox = 0; ox < OUT; ++ox) {
      uint8_t n = count[ox];
      uint32_t R = (sum[ox][0] + n / 2) / n, G = (sum[ox][1] + n / 2) / n, B = (sum[ox][2] + n / 2) / n;
      modelImage[outY * OUT + ox] = (R * 19595 + G * 38470 + B * 7471 + 32768) >> 16;
      sum[ox][0] = sum[ox][1] = sum[ox][2] = count[ox] = 0;
    }
    ++outY;
  }
  return outY == OUT;
}

// 빈 트랩 확인과 자동 크롭.
// QVGA 전체를 8x8 칸으로 나눈 40x30 흑백 썸네일을 빈 트랩 기준과 비교한다.
// 전체 밝기 변화를 뺀 뒤 바뀌었고 이웃 칸도 바뀐 곳을 "뭔가 있다"로 보고, 모델에는 장면 전체 대신 그 주변 정사각형을 넣는다.
// 카메라가 트랩에 고정돼 있어야 하고, 트랩을 옮기면 'B'로 기준을 다시 찍는다.
const uint8_t CELL = 8, TW = SRC_W / CELL, TH = SRC_H / CELL;
const uint16_t THUMB_BYTES = TW * TH;
const uint8_t CELL_DIFF = 20;     // |차이 - 오프셋|이 이 값(0..255)보다 크면 칸이 바뀐 것이다. 'D'로 맞춘다.
const uint8_t MIN_CELLS = 3;      // 바뀐 칸이 이보다 적으면 빈 트랩이다.
const uint8_t ROI_MARGIN = 3;     // 바뀐 상자 각 변에 더하는 칸 수
// 아래쪽 썸네일 줄은 크롭을 고를 때만 빼고, 빈 트랩 판정에는 넣는다.
// 11-30에 앞 막대와 바닥 그림자가 쥐 덩어리와 붙어 크롭이 넓어졌다. 저장 사진을 PC에서 다시 돌리면
// 0줄은 쥐 0.05, 3줄은 0.59(쥐 주변 160px), 4~5줄은 0.49였다.
const uint8_t FLOOR_SKIP_ROWS = 3;
const uint16_t MIN_ROI = 160;     // 크롭 한 변의 하한(QVGA 픽셀). 128 이상이라 확대하지 않는다.
const uint16_t MAX_ROI = SRC_H;   // 11-26 PC 시험: 타이트한 크롭을 3배 확대하면 오판이 났다.
const uint32_t BASELINE_MAGIC = 0x52544231;  // "RTB1"

uint8_t thumb[THUMB_BYTES];
struct BaselineRecord {
  uint32_t magic;
  uint8_t thumb[THUMB_BYTES];
  uint32_t check;
};
BaselineRecord baseline;
bool baselineReady = false;

uint32_t thumbCheck(const uint8_t* t) {
  uint32_t s = BASELINE_MAGIC;
  for (uint16_t i = 0; i < THUMB_BYTES; ++i) s = s * 31 + t[i];
  return s;
}

bool captureThumb() {
  if (!startRgbFrame()) return false;
  uint16_t acc[TW] = {};  // 64픽셀 x 255는 16비트에 들어간다.
  for (uint16_t y = 0; y < SRC_H; ++y) {
    if (!readRow()) return false;
    for (uint16_t x = 0; x < SRC_W; ++x) {
      const uint8_t* p = frameRow + x * 2;
      uint16_t v = (p[0] << 8) | p[1];
      uint32_t r = v >> 11, g = (v >> 5) & 0x3F, b = v & 0x1F;
      r = (r << 3) | (r >> 2); g = (g << 2) | (g >> 4); b = (b << 3) | (b >> 2);
      acc[x / CELL] += (r * 19595 + g * 38470 + b * 7471 + 32768) >> 16;
    }
    if ((y + 1) % CELL) continue;
    for (uint8_t cx = 0; cx < TW; ++cx) {
      thumb[(y / CELL) * TW + cx] = (acc[cx] + CELL * CELL / 2) / (CELL * CELL);
      acc[cx] = 0;
    }
  }
  return true;
}

// roi를 채우고, 기준과 다른 것이 있으면 true.
bool findChange(Roi& roi) {
  roi = CENTER_ROI;
  // 밝기 오프셋은 평균이 아니라 칸 차이의 중앙값이다. 화면 절반을 가리는 어두운 물체가 평균을 끌어내리면
  // 칸 전체가 바뀐 것으로 잡힌다. 11-26에 평균 -45가 그렇게 나왔다.
  {
    uint16_t hist[511] = {};  // 차이 -255..255
    for (uint16_t i = 0; i < THUMB_BYTES; ++i) ++hist[(int)thumb[i] - (int)baseline.thumb[i] + 255];
    uint16_t seen = 0;
    int d = 0;
    while (d < 510 && (seen += hist[d]) <= THUMB_BYTES / 2) ++d;
    roi.offset = d - 255;
  }
  uint8_t bits[(THUMB_BYTES + 7) / 8] = {};
  for (uint16_t i = 0; i < THUMB_BYTES; ++i) {
    int d = abs((int)thumb[i] - (int)baseline.thumb[i] - roi.offset);
    if (d > roi.maxDiff) roi.maxDiff = d > 255 ? 255 : d;
    if (d > CELL_DIFF) bits[i >> 3] |= 1 << (i & 7);
  }
  auto on = [&](int cx, int cy) -> bool {
    if (cx < 0 || cy < 0 || cx >= TW || cy >= TH) return false;
    uint16_t i = cy * TW + cx;
    return (bits[i >> 3] >> (i & 7)) & 1;
  };
  // 상하좌우 이웃도 바뀐 칸만 남긴다. 혼자 바뀐 칸은 대개 노이즈다.
  // 그다음 4방향으로 이어진 덩어리 중 차이 합이 가장 큰 곳만 크롭한다. (11-30)
  // 예전에는 바뀐 칸을 전부 감싸서, 망 밖 풍경이나 빛처럼 흩어진 변화가 세로를 꽉 채웠고 장난감 쥐 점수가 0.03이었다.
  // 쥐만 잘라 같은 모델을 PC에서 돌리면 0.85였다.
  static uint8_t blob[THUMB_BYTES];     // 0은 제외, 그 외는 덩어리 번호(1..255)
  static uint16_t stack[THUMB_BYTES];
  roi.changed = 0;
  for (int cy = 0; cy < TH; ++cy) {
    for (int cx = 0; cx < TW; ++cx) {
      bool keep = on(cx, cy) && (on(cx - 1, cy) || on(cx + 1, cy) || on(cx, cy - 1) || on(cx, cy + 1));
      if (keep) ++roi.changed;
      // 255는 남겼지만 아직 덩어리에 넣지 않은 칸이다. 바닥 줄은 변화로는 세지만 크롭 덩어리에는 넣지 않는다.
      blob[cy * TW + cx] = keep && cy < TH - FLOOR_SKIP_ROWS ? 255 : 0;
    }
  }
  if (roi.changed < MIN_CELLS) return false;
  auto cellDiff = [&](uint16_t i) -> uint16_t {
    return abs((int)thumb[i] - (int)baseline.thumb[i] - roi.offset);
  };
  uint32_t bestScore = 0;
  int x0 = 0, y0 = 0, x1 = -1, y1 = -1;
  uint8_t next = 1;
  for (uint16_t start = 0; start < THUMB_BYTES; ++start) {
    if (blob[start] != 255) continue;
    uint8_t id = next < 254 ? next++ : 254;
    uint32_t score = 0;
    int bx0 = TW, by0 = TH, bx1 = -1, by1 = -1;
    uint16_t top = 0;
    stack[top++] = start;
    blob[start] = id;
    while (top) {
      uint16_t i = stack[--top];
      int cx = i % TW, cy = i / TW;
      score += cellDiff(i);
      if (cx < bx0) bx0 = cx;
      if (cx > bx1) bx1 = cx;
      if (cy < by0) by0 = cy;
      if (cy > by1) by1 = cy;
      const int nx[4] = {cx - 1, cx + 1, cx, cx};
      const int ny[4] = {cy, cy, cy - 1, cy + 1};
      for (int k = 0; k < 4; ++k) {
        if (nx[k] < 0 || ny[k] < 0 || nx[k] >= TW || ny[k] >= TH) continue;
        uint16_t j = ny[k] * TW + nx[k];
        if (blob[j] != 255) continue;
        blob[j] = id;
        stack[top++] = j;
      }
    }
    if (score > bestScore) {
      bestScore = score;
      x0 = bx0; y0 = by0; x1 = bx1; y1 = by1;
    }
  }
  if (x1 < 0) {  // 바닥 줄만 바뀌었으면 그 칸 주변을 자른다.
    for (int cy = TH - FLOOR_SKIP_ROWS; cy < TH; ++cy) {
      for (int cx = 0; cx < TW; ++cx) {
        if (!on(cx, cy)) continue;
        if (x1 < 0 || cx < x0) x0 = cx;
        if (cx > x1) x1 = cx;
        if (y1 < 0 || cy < y0) y0 = cy;
        if (cy > y1) y1 = cy;
      }
    }
  }
  if (roi.changed < MIN_CELLS) return false;
  int px0 = max(0, x0 - ROI_MARGIN) * CELL, px1 = min((int)TW, x1 + 1 + ROI_MARGIN) * CELL;
  int py0 = max(0, y0 - ROI_MARGIN) * CELL, py1 = min((int)TH, y1 + 1 + ROI_MARGIN) * CELL;
  int side = max(px1 - px0, py1 - py0);
  side = constrain(side, (int)MIN_ROI, (int)MAX_ROI);
  int x = constrain((px0 + px1) / 2 - side / 2, 0, (int)SRC_W - side);
  int y = constrain((py0 + py1) / 2 - side / 2, 0, (int)SRC_H - side);
  roi.x = x; roi.y = y; roi.side = side;
  return true;
}

// 기준은 마지막 플래시 섹터에 둔다. 스케치가 약 72%라 그 구간은 비어 있다.
mbed::FlashIAP flashIap;

uint32_t baselineAddress() {
  uint32_t end = flashIap.get_flash_start() + flashIap.get_flash_size();
  return end - flashIap.get_sector_size(end - 1);
}

void loadBaseline() {
  if (flashIap.init() != 0) return;
  flashIap.read(&baseline, baselineAddress(), sizeof(baseline));
  flashIap.deinit();
  baselineReady = baseline.magic == BASELINE_MAGIC && baseline.check == thumbCheck(baseline.thumb);
}

// 플래시 쓰기는 응답을 보낸 뒤 BLE를 잠시 멈추고 flushFlash()에서 한다.
uint8_t flashPending = 0;  // 0 없음, 1 기준 저장, 2 지우기
void requestFlash(bool clear) { flashPending = clear ? 2 : 1; }

bool writeBaseline(bool clear) {
  if (flashIap.init() != 0) return false;
  uint32_t address = baselineAddress();
  int error = flashIap.erase(address, flashIap.get_sector_size(address));
  if (!error && !clear) error = flashIap.program(&baseline, address, sizeof(baseline));
  flashIap.deinit();
  return error == 0;
}

void printRoi(const Roi& roi) {
  if (!Serial) return;
  if (roi.changed < 0) { Serial.println("ROI off (no baseline; 'B' to set)"); return; }
  Serial.print("ROI ");
  Serial.print(roi.x); Serial.print(' ');
  Serial.print(roi.y); Serial.print(' ');
  Serial.print(roi.side); Serial.print(' ');
  Serial.print(roi.changed); Serial.print(' ');
  Serial.print(roi.maxDiff); Serial.print(' ');
  Serial.println(roi.offset);
}

void adoptThumbAsBaseline() {
  baseline.magic = BASELINE_MAGIC;
  memcpy(baseline.thumb, thumb, THUMB_BYTES);
  baseline.check = thumbCheck(baseline.thumb);
  baselineReady = true;
}

// 'B'(USB)와 Trigger 0xB0(BLE)는 지금 빈 트랩 썸네일을 기준으로 RAM과 플래시에 저장한다.
// 썸네일 평균 밝기(0..255)를 돌려주고, 카메라 오류면 -1이다.
int setBaseline() {
  if (!captureThumb()) return -1;
  adoptThumbAsBaseline();
  long sum = 0;
  for (uint16_t i = 0; i < THUMB_BYTES; ++i) sum += thumb[i];
  requestFlash(false);
  if (Serial) {
    Serial.print("BASELINE saved mean");
    Serial.print(' ');
    Serial.println(sum / THUMB_BYTES);
  }
  return sum / THUMB_BYTES;
}

// 'X'(USB)와 Trigger 0xBF(BLE)는 기준을 지우고 가운데 크롭으로 돌아간다. 빈 트랩 검사도 끈다.
void clearBaseline() {
  baselineReady = false;
  requestFlash(true);
  if (Serial) Serial.println("BASELINE cleared");
}

// 기준 갱신. 11-26부터 Nano는 ESP32가 부를 때만 깨어나고, ESP32가 Trigger 0xB1로 갱신을 요청한다.
// AUTO_REFRESH를 켜면 ESP32 없이 Nano 자체 타이머로 돌아간다.
const bool AUTO_REFRESH = false;
// 아직 빈 트랩으로 보일 때만 썸네일을 다시 찍어 기준으로 삼는다.
// 햇빛이나 노출처럼 천천히 변하는 값은 칸 임계를 넘기 전에 따라가고, 트랩을 옮기거나 동물이 들어온 급격한 변화는 받아들이지 않는다.
// 그런 경우는 'B'나 Trigger 0xB0으로 다시 찍는다. RAM은 매번 바꾸고, 플래시는 FLASH_EVERY번마다 써서 수명을 아낀다.
const unsigned long REFRESH_MS = 30UL * 60UL * 1000UL;  // 빛은 천천히 변하므로 30분이면 배터리도 아낀다.
const uint8_t FLASH_EVERY = 2;  // 약 1시간. 삭제 1만 회면 1년은 넘긴다.
unsigned long lastActivity = 0;
uint8_t refreshesSinceFlash = 0;
uint16_t refreshAdopted = 0, refreshKept = 0;

// 기준을 갱신했으면 true.
bool refreshBaseline() {
  if (!baselineReady || !captureThumb()) return false;
  Roi roi;
  bool changed = findChange(roi);
  if (!changed) {
    adoptThumbAsBaseline();
    ++refreshAdopted;
    if (++refreshesSinceFlash >= FLASH_EVERY) {
      refreshesSinceFlash = 0;
      requestFlash(false);
    }
  } else {
    ++refreshKept;
  }
  if (Serial) {
    Serial.print(changed ? "REFRESH kept (change seen) " : "REFRESH updated ");
    printRoi(roi);
  }
  return !changed;
}

void idleRefresh() {
  if (!AUTO_REFRESH || !baselineReady || millis() - lastActivity < REFRESH_MS) return;
  lastActivity = millis();
  if (initializeCamera()) refreshBaseline();
}

// 트랩을 옮기면 기준을 다시 찍는다. 11-27에 ESP32의 30분 갱신을 이 방식으로 바꿨다.
// 대기 중 가속도를 1초에 한 번 읽고, 놓아 둔 기준에서 MOVE_G보다 멀어지면 옮기는 중으로 본다.
// 이후 SETTLE_MS 동안 읽은 값끼리 STILL_G 안에 머물면 새 자리에 놓인 것으로 보고 기준을 다시 찍는다.
// 쥐가 트랩을 흔들고 15초 뒤에도 화면에 있으면 그 쥐가 기준에 들어가는 위험이 있는데, 11-27에 추가 검사 없이 받아들이기로 했다.
// 마지막 판정이 쥐라 동물을 가둔 동안에는 건너뛴다. 흔들린 쥐가 기준이 되면 안 되기 때문이다. 기준을 일부러 지운 경우도 건너뛴다.
const unsigned long IMU_PERIOD_MS = 1000;
const float MOVE_G = 0.08f;               // 약 5도 기울이거나, 들고 움직일 때의 충격
const float STILL_G = 0.04f;              // 놓아 둔 상태의 흔들림. 11-27 실측은 최대 0.026g
const unsigned long SETTLE_MS = 15000UL;  // 30초에서 15초로 줄임 (11-27)
bool imuReady = false, moving = false, holdingTarget = false;
bool restSet = false;
float restA[3], lastA[3];
unsigned long lastImuMs = 0, stillSince = 0;
uint16_t motionResaves = 0;

float gDistance(const float a[3], const float b[3]) {
  float dx = a[0] - b[0], dy = a[1] - b[1], dz = a[2] - b[2];
  return sqrtf(dx * dx + dy * dy + dz * dz);
}

void watchMotion() {
  if (!imuReady || millis() - lastImuMs < IMU_PERIOD_MS) return;
  lastImuMs = millis();
  float a[3];
  if (!imu::readAccel(a)) return;
  float fromLast = gDistance(a, lastA);
  memcpy(lastA, a, sizeof(a));
  if (!restSet) { memcpy(restA, a, sizeof(a)); restSet = true; return; }
  if (!moving) {
    if (gDistance(a, restA) > MOVE_G) {
      moving = true;
      stillSince = millis();
      if (Serial) Serial.println("MOTION: trap moved");
    }
    return;
  }
  if (fromLast > STILL_G) { stillSince = millis(); return; }
  if (millis() - stillSince < SETTLE_MS) return;
  moving = false;
  // 놓인 기울기 검사는 11-27에 시도했다가 뺐다. 트랩은 항상 평평하게 두므로, 실제로 옮겨도 기울기는 비슷하게 남는다.
  memcpy(restA, a, sizeof(a));
  if (holdingTarget || !baselineReady) {
    if (Serial) Serial.println(holdingTarget ? "MOTION: settled, re-baseline skipped (animal held)"
                                             : "MOTION: settled, re-baseline skipped (no baseline)");
    return;
  }
  if (initializeCamera() && setBaseline() >= 0) {
    ++motionResaves;
    if (Serial) Serial.println("MOTION: settled, baseline re-taken");
  }
}

// 'M'(USB): 가속도 한 번과 움직임 상태를 찍어 값을 맞출 때 쓴다.
void printMotion() {
  float a[3];
  if (!imuReady || !imu::readAccel(a)) { Serial.println("IMU: not available"); return; }
  Serial.print("IMU ");
  for (uint8_t i = 0; i < 3; ++i) { Serial.print(a[i], 3); Serial.print(' '); }
  Serial.print(restSet ? gDistance(a, restA) : 0, 3);
  Serial.print(moving ? " moving" : " resting");
  Serial.println(holdingTarget ? " holding" : "");
}

// 'D': 값을 맞출 때 쓴다. 40x30 썸네일을 프레임으로 보낸 뒤 ROI 한 줄을 찍는다.
void sendDiff() {
  if (!captureThumb()) return;
  Roi roi = CENTER_ROI;
  if (baselineReady) findChange(roi);
  Serial.print("FRAME ");
  Serial.println(THUMB_BYTES);
  uint32_t checksum = 0;
  for (uint16_t i = 0; i < THUMB_BYTES; ++i) checksum += thumb[i];
  if (!writeAll(thumb, THUMB_BYTES)) return;
  endFrame(checksum);
  printRoi(roi);
}

bool sendModelImage() {
  Serial.print("FRAME ");
  Serial.println(IMAGE_BYTES);
  uint32_t checksum = 0;
  for (uint32_t i = 0; i < IMAGE_BYTES; ++i) checksum += modelImage[i];
  if (!writeAll(modelImage, IMAGE_BYTES)) return false;
  endFrame(checksum);
  return true;
}

// 'R': 학습 때와 같은 가운데 크롭의 모델 입력 이미지를 보낸다.
void sendModelInput() {
  if (captureModelInput(CENTER_ROI)) sendModelImage();
}

// 'I': 찍어 흑백 이미지를 보내고 INT8 모델을 돌린 뒤 RESULT를 찍는다.
// 순서는 label, target, non_target, ms, arena, input sum이다.
// 점수는 역양자화한 소프트맥스 출력이다. 여기서는 결과만 알리고 문은 움직이지 않는다.
bool modelReady = false;

bool initializeModel() {
  if (modelReady) return true;
  model = tflite::GetModel(g_trap_model);
  if (model->version() != TFLITE_SCHEMA_VERSION) {
    Serial.println("ERROR: model schema version mismatch");
    return false;
  }
  static tflite::MicroMutableOpResolver<5> resolver;
  resolver.AddConv2D(); resolver.AddDepthwiseConv2D();
  resolver.AddMean(); resolver.AddFullyConnected(); resolver.AddSoftmax();
  static tflite::MicroInterpreter staticInterpreter(model, resolver, tensorArena, kTensorArenaSize);
  interpreter = &staticInterpreter;
  if (interpreter->AllocateTensors() != kTfLiteOk) {
    Serial.println("ERROR: AllocateTensors failed (tensor arena too small?)");
    return false;
  }
  TfLiteTensor* input = interpreter->input(0);
  if (input->type != kTfLiteInt8 || input->bytes != IMAGE_BYTES) {
    Serial.println("ERROR: unexpected model input");
    return false;
  }
  modelImage = input->data.uint8;
  modelReady = true;
  return true;
}

// BLE 주변장치 이름은 RatTrap-Nano이고, ESP32(중앙)가 Result를 구독한다.
// Result는 2바이트 action, species다. 11-27 규칙이고, 예전 8바이트의 순번·점수·시간은 ESP32가 잰다.
// 빈 트랩 0xFE/0, 쥐 0x01/1, 쥐 아님 0x00/2, 카메라·모델 실패 0xFE/0xFF.
// 기준 응답은 보낸 trigger를 그대로 돌려준다. 0xB0은 평균 밝기, 0xBF는 0, 0xB1은 1이면 반영 0이면 유지다.
// Trigger에 쓰면 그 바이트 장수(1..5)로 투표하고, 0이나 그 밖은 DEFAULT_SHOTS인 1장이다.
// 0xB0은 지금 빈 트랩을 기준으로 저장하고, 0xBF는 기준을 지우며, 0xB1은 아직 비어 보일 때만 기준을 갱신한다.
BLEService trapService("b4b64077-bf37-4822-ad6b-775bbddd369f");
BLECharacteristic resultChar("def84749-e8b0-4a99-9346-7d8c5a387aae", BLERead | BLENotify, 2);
BLEByteCharacteristic triggerChar("a09c821f-8dab-418e-99b7-1cfcb3621cce", BLEWrite | BLEWriteWithoutResponse);
bool bleReady = false;
// 11-26에 판정은 한 장으로 정했다. 3장 약 13.5초에서 약 5.5초로 줄었고, Trigger 2..5는 여전히 여러 장으로 투표한다.
const uint8_t DEFAULT_SHOTS = 1, MAX_SHOTS = 5;
const uint8_t TRIGGER_SET_BASELINE = 0xB0, TRIGGER_CLEAR_BASELINE = 0xBF, TRIGGER_REFRESH_BASELINE = 0xB1;

void setupBle() {
  if (!BLE.begin()) return;  // BLE가 없어도 USB로는 추론이 된다.
  BLE.setLocalName("RatTrap-Nano");
  // ESP32는 답이 필요할 때만 붙었다가 끊으므로, Nano는 대부분 광고만 한다.
  // 아두이노 BLE 기본 100ms 대신 약 0.5초마다 광고한다. 11-27에 200ms에서 1022.5ms로 늘렸다가, 진입이 9~12초로 늘어 다시 줄였다.
  // 대기 중 라디오가 덜 깨고, 찾는 시간은 조금 길어진다.
  // 50ms의 배수는 피한다. 11-27 실기에서 간격이 딱 1000ms이면 ESP32 스캔(간격 50ms, 창 25ms)이 Nano를 7번 중 0번 찾았다.
  // 광고가 꺼진 구간에 계속 겹쳤고, 500ms도 같은 식이다. 546.25ms는 애플이 권하는 탐색 간격 중 하나다.
  // 11-26에 상시 연결용으로 연결 간격 100~200ms를 시험했는데, 이벤트마다 붙는 방식에서는 서비스 탐색만 느려져 빼 두었다.
  BLE.setAdvertisingInterval(874);  // 0.625ms 단위라 874는 546.25ms다.
  BLE.setAdvertisedService(trapService);
  trapService.addCharacteristic(resultChar);
  trapService.addCharacteristic(triggerChar);
  BLE.addService(trapService);
  uint8_t none[2] = {0xFE, 0xFF};  // 아직 판정 전. notify 전에 읽으면 이 값이 나간다.
  resultChar.writeValue(none, sizeof(none));
  BLE.advertise();
  bleReady = true;
}

const char* const LABEL_NAMES[] = {"target_rodent", "non_target", "empty", "baseline_set", "baseline_cleared",
                                   "baseline_refreshed", "fail"};

// ms와 장수는 USB 출력에만 남고, BLE는 위의 2바이트만 보낸다.
void publishResult(Label label, float meanTarget, unsigned long ms, uint8_t shots, uint8_t targetVotes) {
  (void)ms; (void)shots;
  if (label <= LABEL_EMPTY) holdingTarget = label == LABEL_TARGET;  // 판정일 때만. 기준 응답은 빼 둔다.
  if (!bleReady) return;
  uint8_t packet[2];
  switch (label) {
    case LABEL_TARGET: packet[0] = 0x01; packet[1] = 1; break;
    case LABEL_NON_TARGET: packet[0] = 0x00; packet[1] = 2; break;
    case LABEL_EMPTY: packet[0] = 0xFE; packet[1] = 0; break;
    case LABEL_BASELINE_SET:  // 둘째 바이트는 기준 평균 밝기 0..255
      packet[0] = TRIGGER_SET_BASELINE; packet[1] = (uint8_t)lrintf(constrain(meanTarget, 0.0f, 1.0f) * 255.0f); break;
    case LABEL_BASELINE_CLEARED: packet[0] = TRIGGER_CLEAR_BASELINE; packet[1] = 0; break;
    case LABEL_BASELINE_REFRESHED: packet[0] = TRIGGER_REFRESH_BASELINE; packet[1] = targetVotes; break;
    default: packet[0] = 0xFE; packet[1] = 0xFF; break;  // 실패
  }
  resultChar.writeValue(packet, sizeof(packet));  // 구독한 중앙 장치에 알린다.
}

// 기준이 있으면 썸네일을 먼저 찍어 크롭을 고르고, 없으면 가운데를 자른다.
// 카메라 오류면 false이고, empty는 기준과 차이가 없다는 뜻이다.
bool chooseRoi(Roi& roi, bool& empty) {
  roi = CENTER_ROI;
  empty = false;
  if (!baselineReady) return true;
  if (!captureThumb()) return false;
  empty = !findChange(roi);
  return true;
}

// 한 장: 고른 영역을 찍어 필요하면 흑백 입력을 먼저 보내고, 양자화한 뒤 추론한다.
// 오류를 찍으면 false다. target은 역양자화한 target_rodent 점수다.
bool inferOnce(const Roi& roi, bool sendImage, float& target, unsigned long& ms, long& inputSum) {
  if (!captureModelInput(roi) || (sendImage && !sendModelImage())) return false;
  TfLiteTensor* input = interpreter->input(0);
  const float scale = input->params.scale;
  const int zero = input->params.zero_point;
  int8_t* q = input->data.int8;
  // 배포 모델(train.deploy_model)은 Rescaling 레이어가 없고 흑백 1채널이라 conv1이 접혀 있다.
  // 그래서 x = pixel / 127.5 - 1 을 그 자리에서 양자화한다.
  inputSum = 0;  // PC에서 양자화 입력이 같은지 대조할 때 쓴다.
  for (uint32_t i = 0; i < IMAGE_BYTES; ++i) {
    // lrintf는 반올림이 짝수로 가고, PC의 numpy rint와 같다. 여기서는 픽셀이 전부 .5에 걸린다.
    long v = lrintf((modelImage[i] / 127.5f - 1.0f) / scale) + zero;
    q[i] = v < -128 ? -128 : (v > 127 ? 127 : v);
    inputSum += q[i];
  }
  unsigned long started = millis();
  if (interpreter->Invoke() != kTfLiteOk) {
    Serial.println("ERROR: inference failed");
    return false;
  }
  ms = millis() - started;
  TfLiteTensor* output = interpreter->output(0);
  target = (output->data.int8[0] - output->params.zero_point) * output->params.scale;
  return true;
}

// 'I'(USB): 한 장 찍고 ROI 줄, 이미지, RESULT 순으로 보낸다. 칸은 label, target, non_target, ms, arena, input sum이다.
// 빈 트랩이어도 가운데 크롭으로 모델은 돌려서, 점수를 나중에 비교할 수 있게 둔다.
void runInference(bool sendImage) {
  Roi roi; bool empty;
  if (!chooseRoi(roi, empty)) return;
  printRoi(roi);
  float target; unsigned long ms; long inputSum;
  if (!inferOnce(roi, sendImage, target, ms, inputSum)) return;
  Label label = empty ? LABEL_EMPTY : (target >= kRatScoreMin ? LABEL_TARGET : LABEL_NON_TARGET);
  publishResult(label, target, ms, 1, label == LABEL_TARGET ? 1 : 0);
  if (!Serial) return;
  Serial.print("RESULT ");
  Serial.print(LABEL_NAMES[label]);
  Serial.print(' ');
  Serial.print(target, 4);
  Serial.print(' ');
  Serial.print(1.0f - target, 4);
  Serial.print(' ');
  Serial.print(ms);
  Serial.print(' ');
  Serial.print(interpreter->arena_used_bytes());
  Serial.print(' ');
  Serial.println(inputSum);
  Serial.flush();
}

// 여러 장을 이어서 찍고, target 점수 평균이 kRatScoreMin 이상이면 쥐로 본다.
// 평균은 흔들림이나 자세 때문에 튄 값을 누르고, 쥐로 본 장수도 함께 알린다.
// 기준이 있으면 빈 장은 추론을 건너뛴다. 절반을 넘으면 빈 트랩이고, 아니면 비지 않은 장만으로 평균을 낸다.
// 'V'(USB)는 VOTE 뒤에 label, 평균 target, 장수, 쥐 표, 총 ms, 장별 점수를 찍는다. 빈 장은 E다.
void runVote(uint8_t shots) {
  float scores[MAX_SHOTS], sum = 0;
  bool emptyShot[MAX_SHOTS];
  unsigned long totalMs = 0;
  uint8_t votes = 0, empties = 0;
  for (uint8_t i = 0; i < shots; ++i) {
    Roi roi;
    if (!chooseRoi(roi, emptyShot[i])) { publishResult(LABEL_FAIL, 0, 0, 0, 0); return; }
    scores[i] = 0;
    if (emptyShot[i]) {
      ++empties;
    } else {
      unsigned long ms; long inputSum;
      if (!inferOnce(roi, false, scores[i], ms, inputSum)) { publishResult(LABEL_FAIL, 0, 0, 0, 0); return; }
      sum += scores[i];
      totalMs += ms;
      if (scores[i] >= kRatScoreMin) ++votes;
    }
    if (bleReady) BLE.poll();  // 장과 장 사이에 연결이 끊기지 않게 처리한다.
  }
  bool isEmpty = empties * 2 > shots;
  float mean = isEmpty || empties == shots ? 0 : sum / (shots - empties);
  Label label = isEmpty ? LABEL_EMPTY : (mean >= kRatScoreMin ? LABEL_TARGET : LABEL_NON_TARGET);
  publishResult(label, mean, totalMs, shots, votes);
  if (!Serial) return;
  Serial.print("VOTE ");
  Serial.print(LABEL_NAMES[label]);
  Serial.print(' ');
  Serial.print(mean, 4);
  Serial.print(' ');
  Serial.print(shots);
  Serial.print(' ');
  Serial.print(votes);
  Serial.print(' ');
  Serial.print(totalMs);
  for (uint8_t i = 0; i < shots; ++i) {
    Serial.print(' ');
    if (emptyShot[i]) Serial.print('E');
    else Serial.print(scores[i], 4);
  }
  Serial.println();
  Serial.flush();
}

void setup() {
  // SDK 전역 생성자가 CS를 LOW로 두므로, 명령이 오기 전에는 선택을 해제한다.
  pinMode(CAMERA_CS, OUTPUT);
  digitalWrite(CAMERA_CS, HIGH);
  camera_guard::install(camera.getCameraInstance());
  // 전원 LED를 끄면 1~2mA를 아낀다. 동작 중에도 보드가 꺼진 것처럼 보인다.
  pinMode(LED_PWR, OUTPUT);
  digitalWrite(LED_PWR, LOW);
  Serial.begin(115200);
  // 카메라는 첫 명령에서 초기화해서, 켜질 때 찍는 메시지가 사라지지 않는다.
  loadBaseline();
  imuReady = imu::begin();
  setupBle();
}

void handleTrigger(uint8_t value) {
  if (value == TRIGGER_CLEAR_BASELINE) {
    clearBaseline();
    publishResult(LABEL_BASELINE_CLEARED, 0, 0, 0, 0);
    return;
  }
  if (!initializeCamera()) { publishResult(LABEL_FAIL, 0, 0, 0, 0); return; }  // ESP32에는 바로 0xFE/0xFF가 간다.
  if (value == TRIGGER_SET_BASELINE) {
    int mean = setBaseline();
    if (mean >= 0) publishResult(LABEL_BASELINE_SET, mean / 255.0f, 0, 0, 0);
    return;
  }
  if (value == TRIGGER_REFRESH_BASELINE) {
    if (!baselineReady) { publishResult(LABEL_BASELINE_REFRESHED, 0, 0, 0, 0); return; }
    bool adopted = refreshBaseline();
    publishResult(LABEL_BASELINE_REFRESHED, 0, 0, 0, adopted ? 1 : 0);
    return;
  }
  runVote(value >= 1 && value <= MAX_SHOTS ? value : DEFAULT_SHOTS);
}

// 플래시 삭제가 CPU를 약 85ms 멈추고, BLE 링크도 같은 CPU에서 돈다.
// 11-26 실기에서 ESP32가 붙은 채로 기준을 쓰면 3번에 1번꼴로 연결이 끊기고, 그 뒤 Nano는 리셋 전까지 광고를 못 했다.
// 그래서 응답을 먼저 보낸 다음 연결과 광고를 멈추고 플래시를 쓴 뒤 광고를 다시 켠다. ESP32는 3~5초 뒤에 스스로 다시 붙는다.
void flushFlash() {
  if (!flashPending) return;
  bool clear = flashPending == 2;
  flashPending = 0;
  if (bleReady) {
    unsigned long t = millis();
    while (millis() - t < 300) { BLE.poll(); delay(10); }  // 결과 알림이 나간 뒤에 플래시를 쓴다.
    if (BLE.connected()) BLE.disconnect();
    BLE.stopAdvertise();
    t = millis();
    while (millis() - t < 100) { BLE.poll(); delay(10); }
  }
  bool ok = writeBaseline(clear);
  if (bleReady) BLE.advertise();
  if (Serial) Serial.println(ok ? "FLASH: baseline written" : "FLASH: write failed (RAM baseline still used)");
}

// 1분 동안 아무도 붙지 않으면 광고를 다시 켠다.
unsigned long lastBleOk = 0;
void bleWatchdog() {
  if (!bleReady) return;
  if (BLE.connected()) { lastBleOk = millis(); return; }
  if (millis() - lastBleOk > 60000UL) {
    BLE.advertise();
    lastBleOk = millis();
  }
}

void handleSerialCommand(char command);

void loop() {
  if (bleReady) {
    BLE.poll();
    if (triggerChar.written()) {
      handleTrigger(triggerChar.value());
      lastActivity = millis();
      cameraSleep();
      flushFlash();
      return;
    }
    bleWatchdog();
  }
  if (Serial && Serial.available()) {
    handleSerialCommand(Serial.read());
    lastActivity = millis();
    cameraSleep();
    flushFlash();
    return;
  }
  if (!bleReady || !BLE.connected()) watchMotion();
  idleRefresh();
  cameraSleep();         // 방금 갱신이나 초기화로 깨운 경우가 아니면 그냥 돌아온다.
  flushFlash();
  delay(IDLE_POLL_MS);   // 폴링 사이에 CPU를 재워 배터리를 아낀다.
}

void handleSerialCommand(char command) {
  if (command == 'p' || command == 'P') {
    Serial.println(bleReady ? "BLE: advertising as RatTrap-Nano" : "BLE: not started");
    if (baselineReady) {
      Serial.print("BASELINE: set (empty check + auto crop on), idle refresh ");
      Serial.print(refreshAdopted);
      Serial.print(" updated / ");
      Serial.print(refreshKept);
      Serial.println(" kept");
    } else {
      Serial.println("BASELINE: none (center crop)");
    }
    Serial.print(imuReady ? "IMU: LSM9DS1, re-baselined after move " : "IMU: not found");
    if (imuReady) Serial.println(motionResaves);
    else Serial.println();
    if (initializeCamera()) Serial.println("READY");
  } else if (command == 'c' || command == 'C') {
    if (initializeCamera()) sendJpeg();
  } else if (command == 'r' || command == 'R') {
    if (initializeCamera()) sendModelInput();
  } else if (command == 'i' || command == 'I') {
    if (initializeCamera()) runInference(true);
  } else if (command == 'v' || command == 'V') {
    if (initializeCamera()) runVote(DEFAULT_SHOTS);
  } else if (command == 'b' || command == 'B') {
    if (initializeCamera()) setBaseline();
  } else if (command == 'x' || command == 'X') {
    clearBaseline();
  } else if (command == 'd' || command == 'D') {
    if (initializeCamera()) sendDiff();
  } else if (command == 'm' || command == 'M') {
    printMotion();
  } else if (command == 'f' || command == 'F') {  // 시험용으로 유휴 갱신을 지금 돌린다.
    if (!baselineReady) Serial.println("REFRESH skipped (no baseline)");
    else if (initializeCamera()) refreshBaseline();
  }
}
