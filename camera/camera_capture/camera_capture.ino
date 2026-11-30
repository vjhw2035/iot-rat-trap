#include <SPI.h>
// TFLite Micro first: Arducam's ArducamCamera.h does "#define Bool char", which breaks flatbuffers.
#include <Chirale_TensorFlowLite.h>
#include "tensorflow/lite/micro/micro_mutable_op_resolver.h"
#include "tensorflow/lite/micro/micro_interpreter.h"
#include "tensorflow/lite/schema/schema_generated.h"
#include "model_data.h"  // runs/a025-128-synth-01 (11-27, trap-background composites; previous: tag model-kd-01), deploy export: no Rescaling, 1 gray channel (classes: target_rodent, non_target)
#include <ArduinoBLE.h>
#include <Arducam_Mega.h>
#include "camera_guard.h"
#include "trap_types.h"
#include "imu_lsm9ds1.h"
#include "FlashIAP.h"  // baseline thumbnail survives power-off

// Nano 33 BLE: SCK=D13, MISO=D12, MOSI=D11, CS=D10.
// Camera VCC=3.3V, GND=GND. Test in a well-lit room first.
const int CAMERA_CS = 10;
Arducam_Mega camera(CAMERA_CS);
bool cameraReady = false;
CAM_IMAGE_MODE lastMode = CAM_IMAGE_MODE_NONE;
CAM_IMAGE_PIX_FMT lastFormat = CAM_IMAGE_PIX_FMT_NONE;
const uint32_t FIFO_SPI_HZ = 4000000;  // FIFO reads only; registers stay at 1 MHz.
const unsigned long IDLE_POLL_MS = 100;    // loop() sleeps this long when idle (mbed delay lets the CPU sleep); adds <=0.1 s latency

// TFLite Micro. Arena size from measurement (see RESULT's last field).
constexpr int kTensorArenaSize = 128 * 1024;  // hardware: 125,556 B used (1-channel deploy model)
alignas(16) static uint8_t tensorArena[kTensorArenaSize];
const tflite::Model* model = nullptr;
tflite::MicroInterpreter* interpreter = nullptr;

bool initializeCamera() {
  if (cameraReady) return true;
  Serial.println("INIT: initializing camera...");
  Serial.flush();
  // Reinitialize after Arduino startup; the SDK also calls SPI.begin()
  // from its global constructor. Use an explicit conservative SPI mode.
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
  // SDK 3.0.0 may return SUCCESS even for an unknown sensor ID.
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

// Same burst protocol as the SDK's readBuff, but one block transfer instead of
// one SPI.transfer() call per byte (the SDK's Arduino port has no block path).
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

// Camera low power between commands (battery). Sensor 0x84 (SENSOR_3MP_2): the SDK writes a sensor
// register; its I2C waits are bounded by camera_guard. If waking fails, the camera is re-initialized
// (begin() resets the sensor, which also wakes it).
bool cameraAsleep = false;

void cameraSleep() {
  if (!cameraReady || cameraAsleep) return;
  camera_guard::start("sleep");
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  camera.lowPowerOn();
  SPI.endTransaction();
  if (camera_guard::failed()) {
    cameraReady = false;  // next command re-initializes
    if (Serial) camera_guard::report();
    return;
  }
  cameraAsleep = true;
}

// Hardware 11-26: after the SDK's lowPowerOff() (even +1 s settle) every capture returned an invalid
// FIFO length. So waking = full re-initialization (begin() resets the sensor), about +1.5 s per command.
bool cameraWake() {
  if (!cameraAsleep) return true;
  cameraAsleep = false;
  cameraReady = false;
  return initializeCamera();
}

// Returns the FIFO length, or 0 after reporting an error.
uint32_t takePhoto(CAM_IMAGE_MODE mode, CAM_IMAGE_PIX_FMT format) {
  if (!cameraWake()) return 0;
  Serial.println("CAPTURE: taking photo...");
  Serial.flush();
  camera_guard::start("capture");
  SPI.beginTransaction(SPISettings(1000000, MSBFIRST, SPI_MODE0));
  CamStatus status = camera.takePicture(mode, format);
  // Resolution and format changes can take effect one frame late (seen on
  // hardware), so discard the first frame after a switch.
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

// Frame protocol: "FRAME <n>", exactly n bytes, then "\nEND <byte sum>".
void endFrame(uint32_t checksum) {
  Serial.print("\nEND ");
  Serial.println(checksum);
  Serial.flush();
}

// 'C': QVGA JPEG for viewing/datasets, streamed as-is.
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

// Model input: a square region of a QVGA RGB565 frame (default: center 240x240), box-averaged to
// 128x128 in 8-bit RGB, then Pillow "L" luma -> 128x128 8-bit gray. Must match common.py load_image.
const uint16_t SRC_W = 320, SRC_H = 240, CROP = 240, CROP_X = (SRC_W - CROP) / 2;
const uint16_t OUT = 128;
const uint32_t IMAGE_BYTES = OUT * OUT;
// The gray image is captured straight into the model's 1-channel input tensor (no separate buffer).
uint8_t* modelImage = nullptr;
bool initializeModel();
static uint8_t frameRow[SRC_W * 2];  // one RGB565 row; frames are streamed, never stored whole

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
      sum[ox][0] += (r << 3) | (r >> 2);  // expand to 8-bit like a decoded photo
      sum[ox][1] += (g << 2) | (g >> 4);
      sum[ox][2] += (b << 3) | (b >> 2);
      ++count[ox];
    }
    uint16_t sy = y - roi.y;
    if ((sy + 1) * OUT / side == sy * OUT / side) continue;  // output row not complete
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

// ---- Empty-trap check and auto crop ----
// A 40x30 gray thumbnail of the whole QVGA frame (8x8 pixel cells) is compared with a baseline thumbnail
// of the empty trap. Cells that changed (after removing the overall brightness change) and have a changed
// neighbour mark "something is here"; the model then sees a square crop around them instead of the
// whole scene. Needs the camera fixed to the trap; re-run 'B' after moving it.
const uint8_t CELL = 8, TW = SRC_W / CELL, TH = SRC_H / CELL;
const uint16_t THUMB_BYTES = TW * TH;
const uint8_t CELL_DIFF = 20;     // cell changed if |difference - offset| > this (0..255). Tune with 'D'.
const uint8_t MIN_CELLS = 3;      // fewer changed cells -> empty
const uint8_t ROI_MARGIN = 3;     // cells added on each side of the changed box
// Bottom thumbnail rows left out of the crop choice (not of the empty check). 11-30: the trap's front bar and
// floor shadow in the bottom rows joined the rat's blob and widened the crop; PC replay of the saved photos:
// 0 rows -> rat 0.05, 3 rows -> 0.59 (160px crop around the rat), 4-5 rows -> 0.49.
const uint8_t FLOOR_SKIP_ROWS = 3;
const uint16_t MIN_ROI = 160;     // crop side limits in QVGA pixels; >= 128 so the crop is never upscaled
const uint16_t MAX_ROI = SRC_H;   // (PC test 11-26: tight crops upscaled 3x misclassified)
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
  uint16_t acc[TW] = {};  // 64 pixels x 255 fits in 16 bits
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

// Fills roi; returns true when something differs from the baseline.
bool findChange(Roi& roi) {
  roi = CENTER_ROI;
  // Brightness offset = MEDIAN cell difference, not the mean: a large dark object (e.g. a phone
  // covering half the view) drags the mean and would mark every cell changed (seen 11-26: mean -45).
  {
    uint16_t hist[511] = {};  // difference -255..255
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
  // Keep cells with a changed 4-neighbour (isolated cells are usually noise), then group them into
  // 4-connected blobs and crop around the blob with the largest summed difference (11-30). Before, the crop
  // covered every changed cell, so small changes spread over the frame (outside view through the mesh,
  // light) made it the full frame height and a clearly visible toy rat scored 0.03; a crop around the
  // rat alone scored 0.85 on the PC with the same model.
  static uint8_t blob[THUMB_BYTES];     // 0 = not kept, else blob number (1..255)
  static uint16_t stack[THUMB_BYTES];
  roi.changed = 0;
  for (int cy = 0; cy < TH; ++cy) {
    for (int cx = 0; cx < TW; ++cx) {
      bool keep = on(cx, cy) && (on(cx - 1, cy) || on(cx + 1, cy) || on(cx, cy - 1) || on(cx, cy + 1));
      if (keep) ++roi.changed;
      // 255 = kept, not yet assigned. Floor rows count as changed but never start or join a crop blob.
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
  if (x1 < 0) {  // only floor rows changed: crop around those cells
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

// Baseline persists in the last flash sector (sketch uses ~72%, so it is free).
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

// Flash writes are deferred to flushFlash() (after the reply is sent, with BLE paused): see there.
uint8_t flashPending = 0;  // 0 none, 1 write baseline, 2 erase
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

// 'B' (USB) / Trigger 0xB0 (BLE): store the current (empty-trap) thumbnail as the baseline, in RAM and flash.
// Returns the thumbnail mean brightness (0..255), or -1 on a camera error.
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

// 'X' (USB) / Trigger 0xBF (BLE): forget the baseline (back to center crop, no empty check).
void clearBaseline() {
  baselineReady = false;
  requestFlash(true);
  if (Serial) Serial.println("BASELINE cleared");
}

// Baseline refresh (option 2). Since 11-26 the Nano only wakes for the ESP32: the ESP32 asks for a refresh
// with Trigger 0xB1 (e.g. every 30 min while nothing happens). AUTO_REFRESH = true brings back the Nano's own
// timer (useful without an ESP32).
const bool AUTO_REFRESH = false;
// Refresh: re-take the thumbnail and adopt it
// when it still counts as empty. This follows slow changes (daylight, exposure) so they never build up past
// the cell threshold. A sudden change (moved trap, moved object outside, an animal) is NOT absorbed:
// that needs 'B' / Trigger 0xB0. RAM copy every time; flash every FLASH_EVERY refreshes (flash wear).
const unsigned long REFRESH_MS = 30UL * 60UL * 1000UL;  // light changes slowly; 30 min saves battery
const uint8_t FLASH_EVERY = 2;  // ~1 hour; 10k erase cycles -> > 1 year
unsigned long lastActivity = 0;
uint8_t refreshesSinceFlash = 0;
uint16_t refreshAdopted = 0, refreshKept = 0;

// Returns true when the baseline was updated.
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

// Moved-trap re-baseline (11-27, replaces the ESP32's 30-min refresh). While idle the accelerometer is read
// once a second. A reading more than MOVE_G away from the resting reference means the trap is being moved;
// once readings stay within STILL_G of each other for SETTLE_MS, the trap is at its new place and the
// baseline is re-taken. Known risk: a rat that shook the trap and is still in view 15 s later becomes part
// of the baseline (user decision 11-27: accepted, no extra check). Skipped while an animal is held (last decision target_rodent: a rat shaking the
// trap must not become the baseline) and when there is no baseline (cleared on purpose).
const unsigned long IMU_PERIOD_MS = 1000;
const float MOVE_G = 0.08f;               // ~5 degrees of tilt, or a jolt while carried
const float STILL_G = 0.04f;              // resting noise between readings measured up to 0.026 g (11-27)
const unsigned long SETTLE_MS = 15000UL;  // 30 s -> 15 s (user, 11-27)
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
  // No resting-tilt check (tried 11-27): the trap is always set down flat, so a real move keeps the tilt too.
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

// 'M' (USB): one accelerometer reading and the motion state (tuning).
void printMotion() {
  float a[3];
  if (!imuReady || !imu::readAccel(a)) { Serial.println("IMU: not available"); return; }
  Serial.print("IMU ");
  for (uint8_t i = 0; i < 3; ++i) { Serial.print(a[i], 3); Serial.print(' '); }
  Serial.print(restSet ? gDistance(a, restA) : 0, 3);
  Serial.print(moving ? " moving" : " resting");
  Serial.println(holdingTarget ? " holding" : "");
}

// 'D': diagnostics for tuning. Sends the 40x30 thumbnail as a frame, then the ROI line.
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

// 'R': send the model input image (center crop, as in training).
void sendModelInput() {
  if (captureModelInput(CENTER_ROI)) sendModelImage();
}

// 'I': capture, send the gray image, run the INT8 model, then print "RESULT <label> <target> <non_target> <ms> <arena> <input sum>".
// Scores are dequantized softmax outputs. The board only reports; it never actuates here.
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

// BLE. Peripheral "RatTrap-Nano"; the ESP32 (central) subscribes to Result.
// Result: 2 bytes = action, species (team rule 11-27; was 8 bytes with seq/score/ms/votes - timing is the ESP32's):
//   empty 0xFE/0, rat 0x01/1, not a rat 0x00/2, failure (camera/model error) 0xFE/0xFF.
//   Baseline replies echo the trigger: 0xB0/mean brightness, 0xBF/0, 0xB1/1 adopted or 0 kept.
// Writing to Trigger runs a vote: the byte is the number of shots (1..5; 0 or other -> DEFAULT_SHOTS = 1).
// Special Trigger values: 0xB0 = take the baseline now (empty trap!), 0xBF = clear the baseline,
// 0xB1 = refresh the baseline if the view still counts as empty.
BLEService trapService("b4b64077-bf37-4822-ad6b-775bbddd369f");
BLECharacteristic resultChar("def84749-e8b0-4a99-9346-7d8c5a387aae", BLERead | BLENotify, 2);
BLEByteCharacteristic triggerChar("a09c821f-8dab-418e-99b7-1cfcb3621cce", BLEWrite | BLEWriteWithoutResponse);
bool bleReady = false;
// 11-26: one photo per decision (team decision; ~5.5 s instead of ~13.5 s for 3). Trigger 2..5 still votes.
const uint8_t DEFAULT_SHOTS = 1, MAX_SHOTS = 5;
const uint8_t TRIGGER_SET_BASELINE = 0xB0, TRIGGER_CLEAR_BASELINE = 0xBF, TRIGGER_REFRESH_BASELINE = 0xB1;

void setupBle() {
  if (!BLE.begin()) return;  // inference still works over USB without BLE
  BLE.setLocalName("RatTrap-Nano");
  // Battery: the ESP32 hub connects only when it needs an answer (then disconnects and deep-sleeps), so the
  // Nano mostly advertises. Advertise about every 0.5 s instead of ArduinoBLE's 100 ms (11-27; was 200 ms,
  // then 1022.5 ms which made one entry 9-12 s): fewer radio wakeups while idle, a little slower to find.
  // Not a multiple of 50 ms: hardware 11-27, with exactly 1000 ms the ESP32 (scan interval 50 ms, window 25 ms)
  // found the Nano 0 times in 7 - the advertisement kept landing in the same off-window phase (500 ms would too).
  // 546.25 ms is one of Apple's recommended discovery intervals.
  // (A 100-200 ms connection interval was tried 11-26 for a
  // permanently connected ESP32; removed because with per-event connections it only slows service discovery.)
  BLE.setAdvertisingInterval(874);  // units of 0.625 ms = 546.25 ms
  BLE.setAdvertisedService(trapService);
  trapService.addCharacteristic(resultChar);
  trapService.addCharacteristic(triggerChar);
  BLE.addService(trapService);
  uint8_t none[2] = {0xFE, 0xFF};  // nothing decided yet (read before any notify)
  resultChar.writeValue(none, sizeof(none));
  BLE.advertise();
  bleReady = true;
}

const char* const LABEL_NAMES[] = {"target_rodent", "non_target", "empty", "baseline_set", "baseline_cleared",
                                   "baseline_refreshed", "fail"};

// ms and shots stay for the USB lines only; BLE sends the 2-byte rule above.
void publishResult(Label label, float meanTarget, unsigned long ms, uint8_t shots, uint8_t targetVotes) {
  (void)ms; (void)shots;
  if (label <= LABEL_EMPTY) holdingTarget = label == LABEL_TARGET;  // decisions only, not baseline replies
  if (!bleReady) return;
  uint8_t packet[2];
  switch (label) {
    case LABEL_TARGET: packet[0] = 0x01; packet[1] = 1; break;
    case LABEL_NON_TARGET: packet[0] = 0x00; packet[1] = 2; break;
    case LABEL_EMPTY: packet[0] = 0xFE; packet[1] = 0; break;
    case LABEL_BASELINE_SET:  // second byte = baseline mean brightness 0..255
      packet[0] = TRIGGER_SET_BASELINE; packet[1] = (uint8_t)lrintf(constrain(meanTarget, 0.0f, 1.0f) * 255.0f); break;
    case LABEL_BASELINE_CLEARED: packet[0] = TRIGGER_CLEAR_BASELINE; packet[1] = 0; break;
    case LABEL_BASELINE_REFRESHED: packet[0] = TRIGGER_REFRESH_BASELINE; packet[1] = targetVotes; break;
    default: packet[0] = 0xFE; packet[1] = 0xFF; break;  // LABEL_FAIL
  }
  resultChar.writeValue(packet, sizeof(packet));  // notifies subscribed centrals
}

// Empty check: with a baseline, take a thumbnail first and pick the crop. Without one, center crop.
// Returns false on a camera error; empty = nothing differs from the baseline.
bool chooseRoi(Roi& roi, bool& empty) {
  roi = CENTER_ROI;
  empty = false;
  if (!baselineReady) return true;
  if (!captureThumb()) return false;
  empty = !findChange(roi);
  return true;
}

// One shot: capture the chosen crop (optionally send the exact gray input first), quantize, invoke.
// Returns false after printing an error. target = dequantized target_rodent score.
bool inferOnce(const Roi& roi, bool sendImage, float& target, unsigned long& ms, long& inputSum) {
  if (!captureModelInput(roi) || (sendImage && !sendModelImage())) return false;
  TfLiteTensor* input = interpreter->input(0);
  const float scale = input->params.scale;
  const int zero = input->params.zero_point;
  int8_t* q = input->data.int8;
  // Deploy model (train.deploy_model): no Rescaling layer and 1 gray channel (conv1 folded),
  // so x = pixel / 127.5 - 1 is quantized in place.
  inputSum = 0;  // lets the PC confirm the quantized input is identical
  for (uint32_t i = 0; i < IMAGE_BYTES; ++i) {
    // lrintf = round half to even, same as numpy rint on the PC (every pixel lands on .5 here).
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

// 'I' (USB): one shot, "ROI ..." line, image, then "RESULT <label> <target> <non_target> <ms> <arena> <input sum>".
// Diagnostic: the model still runs on an empty trap (center crop) so its score can be compared.
void runInference(bool sendImage) {
  Roi roi; bool empty;
  if (!chooseRoi(roi, empty)) return;
  printRoi(roi);
  float target; unsigned long ms; long inputSum;
  if (!inferOnce(roi, sendImage, target, ms, inputSum)) return;
  Label label = empty ? LABEL_EMPTY : (target >= 0.5f ? LABEL_TARGET : LABEL_NON_TARGET);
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

// Vote: several consecutive shots, decision on the MEAN target score (>= 0.5 -> target_rodent).
// Averaging smooths blur/pose outliers; the vote count is reported too.
// With a baseline, empty shots skip inference; more than half empty -> "empty", otherwise the mean
// is over the non-empty shots.
// 'V' (USB) prints "VOTE <label> <mean target> <shots> <target votes> <total ms> <s1> <s2> ..." (E = empty shot).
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
      if (scores[i] >= 0.5f) ++votes;
    }
    if (bleReady) BLE.poll();  // keep the connection serviced between shots
  }
  bool isEmpty = empties * 2 > shots;
  float mean = isEmpty || empties == shots ? 0 : sum / (shots - empties);
  Label label = isEmpty ? LABEL_EMPTY : (mean >= 0.5f ? LABEL_TARGET : LABEL_NON_TARGET);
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
  // The SDK's global constructor leaves CS low; deselect until a command arrives.
  pinMode(CAMERA_CS, OUTPUT);
  digitalWrite(CAMERA_CS, HIGH);
  camera_guard::install(camera.getCameraInstance());
  // Battery: power LED off (about 1-2 mA saved; the board looks "off" while running).
  pinMode(LED_PWR, OUTPUT);
  digitalWrite(LED_PWR, LOW);
  Serial.begin(115200);
  // Camera initializes on the first command, so startup messages are not lost.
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
  if (!initializeCamera()) { publishResult(LABEL_FAIL, 0, 0, 0, 0); return; }  // ESP32 gets 0xFE/0xFF at once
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

// A flash erase stalls the CPU ~85 ms, and the BLE link layer runs on the same CPU. Hardware 11-26: writing
// the baseline while the ESP32 was connected dropped the link about 1 time in 3, and afterwards the Nano never
// advertised again until reset. So the reply goes out first, then BLE is paused (disconnect + stop
// advertising), flash is written, and advertising resumes; the ESP32 reconnects on its own (~3-5 s).
void flushFlash() {
  if (!flashPending) return;
  bool clear = flashPending == 2;
  flashPending = 0;
  if (bleReady) {
    unsigned long t = millis();
    while (millis() - t < 300) { BLE.poll(); delay(10); }  // let the result notification go out
    if (BLE.connected()) BLE.disconnect();
    BLE.stopAdvertise();
    t = millis();
    while (millis() - t < 100) { BLE.poll(); delay(10); }
  }
  bool ok = writeBaseline(clear);
  if (bleReady) BLE.advertise();
  if (Serial) Serial.println(ok ? "FLASH: baseline written" : "FLASH: write failed (RAM baseline still used)");
}

// Safety net: if nobody has been connected for a minute, (re)start advertising.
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
  cameraSleep();         // no-op unless a refresh (or init) just woke it
  flushFlash();
  delay(IDLE_POLL_MS);   // battery: let the CPU sleep between polls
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
  } else if (command == 'f' || command == 'F') {  // run the idle refresh now (testing)
    if (!baselineReady) Serial.println("REFRESH skipped (no baseline)");
    else if (initializeCamera()) refreshBaseline();
  }
}
