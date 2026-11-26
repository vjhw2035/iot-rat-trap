#pragma once
// nano_link: ESP32 (BLE central) side of the link to the camera Nano "RatTrap-Nano" (BLE peripheral).
// Drop nano_link.h / nano_link.cpp into your sketch folder, call nanoLink.begin() in setup() and
// nanoLink.update() in loop(). See ESP32_INTERFACE.md for the protocol.
//
// Library: ArduinoBLE (same library as the Nano side; supports Arduino Nano ESP32).
// Do not mix with the ESP32 core's own BLE / NimBLE libraries in the same sketch.
//
// Timing note: connect() and discoverAttributes() block for ~1-3 s while (re)connecting.
// Everything else returns immediately; results arrive through the callback.
#include <Arduino.h>
#include <ArduinoBLE.h>

namespace nano_link {

enum class Label : uint8_t {
  TargetRodent = 0,     // rat/mouse -> keep the door closed
  NonTarget = 1,        // other animal -> release
  Empty = 2,            // nothing differs from the empty-trap baseline (false trigger)
  BaselineSet = 3,      // reply to requestBaseline()
  BaselineCleared = 4,  // reply to clearBaseline()
  BaselineRefreshed = 5, // reply to requestRefresh(); targetVotes 1 = adopted, 0 = kept (change seen)
  Timeout = 254,        // no reply in time (generated here, not sent by the Nano)
  Unknown = 255,
};

const char* labelName(Label label);

struct Result {
  uint16_t seq;         // increases per result on the Nano (restarts at 1 after a Nano reset)
  Label label;
  float targetScore;    // 0..1 mean target_rodent score over non-empty shots (BaselineSet: baseline brightness/255)
  uint16_t inferenceMs; // total inference time on the Nano
  uint8_t shots;        // photos taken
  uint8_t targetVotes;  // photos scored >= 0.5 as target
  bool requested;       // true if this answers a request made through this module
  uint32_t elapsedMs;   // request -> result time (0 if not requested)
};

using ResultCallback = void (*)(const Result&);
using StateCallback = void (*)(bool connected);

class Link {
 public:
  // Call after BLE is not yet started elsewhere. Returns false if BLE.begin() fails.
  bool begin(ResultCallback onResult, StateCallback onState = nullptr);
  // Call every loop(); keeps scanning/reconnecting and delivers results.
  void update();

  bool connected() const { return state_ == State::Connected; }
  bool busy() const { return pending_; }

  // Each returns false (and does nothing) when not connected or a request is still pending.
  bool requestVote(uint8_t shots = 1);   // 1..5 photos (team default 1), mean score decides; ~5.5 s for 1
  bool requestBaseline();                // ONLY when the trap is empty and nobody is touching it
  bool clearBaseline();
  // Re-take the baseline only if the trap still looks empty (follows slow light changes; never absorbs
  // an animal). Send it periodically while nothing happens, e.g. every 30 min. The Nano never wakes on its own.
  bool requestRefresh();

 private:
  enum class State { Idle, Scanning, Connected };
  bool write(uint8_t value, uint32_t timeoutMs);
  void startScan();
  void connectTo(BLEDevice& device);
  void handleNotification();

  State state_ = State::Idle;
  BLEDevice peripheral_;
  BLECharacteristic result_;
  BLECharacteristic trigger_;
  ResultCallback onResult_ = nullptr;
  StateCallback onState_ = nullptr;
  bool pending_ = false;
  uint32_t requestedAt_ = 0;
  uint32_t timeoutMs_ = 0;
  uint32_t lastScanStart_ = 0;
};

}  // namespace nano_link

extern nano_link::Link nanoLink;
