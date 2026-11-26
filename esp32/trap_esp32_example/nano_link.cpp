#include "nano_link.h"

nano_link::Link nanoLink;

namespace nano_link {

// Must match camera/camera_capture/camera_capture.ino on the Nano.
const char* const DEVICE_NAME = "RatTrap-Nano";
const char* const SERVICE_UUID = "b4b64077-bf37-4822-ad6b-775bbddd369f";
const char* const RESULT_UUID = "def84749-e8b0-4a99-9346-7d8c5a387aae";
const char* const TRIGGER_UUID = "a09c821f-8dab-418e-99b7-1cfcb3621cce";
const uint8_t TRIGGER_SET_BASELINE = 0xB0;
const uint8_t TRIGGER_CLEAR_BASELINE = 0xBF;
const uint8_t TRIGGER_REFRESH_BASELINE = 0xB1;

// Measured ESP32 <-> Nano (11-26): 3-photo vote 13.5-13.7 s, empty trap 3.8-4.4 s, baseline 2.8 s.
// After a baseline write/clear (and hourly refresh flash write) the Nano drops the link on purpose while it
// writes flash; this module reconnects by itself in ~1-2 s. Timeouts leave margin.
const uint32_t VOTE_TIMEOUT_PER_SHOT_MS = 8000;
const uint32_t VOTE_TIMEOUT_BASE_MS = 5000;
const uint32_t BASELINE_TIMEOUT_MS = 10000;
const uint32_t RESCAN_MS = 10000;  // restart a scan that found nothing

const char* labelName(Label label) {
  switch (label) {
    case Label::TargetRodent: return "target_rodent";
    case Label::NonTarget: return "non_target";
    case Label::Empty: return "empty";
    case Label::BaselineSet: return "baseline_set";
    case Label::BaselineCleared: return "baseline_cleared";
    case Label::BaselineRefreshed: return "baseline_refreshed";
    case Label::Fail: return "fail";
    case Label::Timeout: return "timeout";
    default: return "unknown";
  }
}

bool Link::begin(ResultCallback onResult, StateCallback onState) {
  onResult_ = onResult;
  onState_ = onState;
  if (!BLE.begin()) return false;
  startScan();
  return true;
}

void Link::startScan() {
  BLE.scanForUuid(SERVICE_UUID);
  lastScanStart_ = millis();
  state_ = State::Scanning;
}

void Link::connectTo(BLEDevice& device) {
  BLE.stopScan();
  if (!device.connect()) { startScan(); return; }          // blocks ~1 s
  if (!device.discoverAttributes()) {                      // blocks ~1-2 s
    device.disconnect();
    startScan();
    return;
  }
  result_ = device.characteristic(RESULT_UUID);
  trigger_ = device.characteristic(TRIGGER_UUID);
  if (!result_ || !trigger_ || !result_.canSubscribe() || !result_.subscribe()) {
    device.disconnect();
    startScan();
    return;
  }
  peripheral_ = device;
  state_ = State::Connected;
  if (onState_) onState_(true);
}

void Link::update() {
  BLE.poll();
  switch (state_) {
    case State::Idle:
      return;
    case State::Scanning: {
      BLEDevice found = BLE.available();
      if (found && found.localName() == DEVICE_NAME) {
        connectTo(found);
      } else if (millis() - lastScanStart_ > RESCAN_MS) {
        BLE.stopScan();
        startScan();
      }
      return;
    }
    case State::Connected:
      if (!peripheral_.connected()) {
        state_ = State::Idle;
        if (pending_ && onResult_) {
          Result r{};
          r.label = Label::Timeout;
          r.requested = true;
          r.elapsedMs = millis() - requestedAt_;
          onResult_(r);
        }
        pending_ = false;
        if (onState_) onState_(false);
        startScan();
        return;
      }
      if (result_.valueUpdated()) handleNotification();
      if (pending_ && millis() - requestedAt_ > timeoutMs_) {
        pending_ = false;
        if (onResult_) {
          Result r{};
          r.label = Label::Timeout;
          r.requested = true;
          r.elapsedMs = millis() - requestedAt_;
          onResult_(r);
        }
      }
      return;
  }
}

void Link::handleNotification() {
  uint8_t b[2] = {};
  if (result_.readValue(b, sizeof(b)) != sizeof(b)) return;
  Result r;
  r.action = b[0];
  r.species = r.value = b[1];
  if (b[0] == 0x01 && b[1] == 1) r.label = Label::TargetRodent;
  else if (b[0] == 0x00 && b[1] == 2) r.label = Label::NonTarget;
  else if (b[0] == 0xFE && b[1] == 0) r.label = Label::Empty;
  else if (b[0] == 0xFE && b[1] == 0xFF) r.label = Label::Fail;
  else if (b[0] == TRIGGER_SET_BASELINE) r.label = Label::BaselineSet;
  else if (b[0] == TRIGGER_CLEAR_BASELINE) r.label = Label::BaselineCleared;
  else if (b[0] == TRIGGER_REFRESH_BASELINE) r.label = Label::BaselineRefreshed;
  else r.label = Label::Unknown;
  r.requested = pending_;
  r.elapsedMs = pending_ ? millis() - requestedAt_ : 0;
  pending_ = false;
  if (onResult_) onResult_(r);
}

bool Link::write(uint8_t value, uint32_t timeoutMs) {
  if (state_ != State::Connected || pending_) return false;
  if (!trigger_.writeValue(value)) return false;
  pending_ = true;
  requestedAt_ = millis();
  timeoutMs_ = timeoutMs;
  return true;
}

bool Link::requestVote(uint8_t shots) {
  if (shots < 1 || shots > 5) shots = 3;
  return write(shots, VOTE_TIMEOUT_BASE_MS + VOTE_TIMEOUT_PER_SHOT_MS * shots);
}

bool Link::requestBaseline() { return write(TRIGGER_SET_BASELINE, BASELINE_TIMEOUT_MS); }

bool Link::clearBaseline() { return write(TRIGGER_CLEAR_BASELINE, BASELINE_TIMEOUT_MS); }

bool Link::requestRefresh() { return write(TRIGGER_REFRESH_BASELINE, BASELINE_TIMEOUT_MS); }

}  // namespace nano_link
