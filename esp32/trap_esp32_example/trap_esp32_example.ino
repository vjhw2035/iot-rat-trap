// Example for the ESP32 side (Arduino Nano ESP32): how to use nano_link with an entry sensor and a door.
// Merge into the existing ESP32 sketch: copy nano_link.h/.cpp, then move the pieces marked "MERGE".
//
// Test without sensors: Serial Monitor 115200, send  v = decide (1 photo), b = baseline, x = clear baseline,
// r = refresh baseline now.
// Or pull ENTRY_PIN to GND (button) to simulate the entry sensor.
// Onboard RGB LED: red = target_rodent, green = non_target, blue = empty, white = baseline set,
// off = not connected to the Nano.
#include "nano_link.h"

const int ENTRY_PIN = D2;                 // MERGE: replace with the real entry sensor read
const uint8_t VOTE_SHOTS = 1;  // 11-26 team decision: one photo per decision
const unsigned long ENTRY_DEBOUNCE_MS = 200;
// The Nano sleeps until the ESP32 asks for something; ask for a baseline refresh while the trap is quiet.
const unsigned long REFRESH_EVERY_MS = 30UL * 60UL * 1000UL;
unsigned long lastNanoRequest = 0;

// Nano ESP32 onboard RGB LED is active LOW.
void showColor(bool r, bool g, bool b) {
  digitalWrite(LED_RED, r ? LOW : HIGH);
  digitalWrite(LED_GREEN, g ? LOW : HIGH);
  digitalWrite(LED_BLUE, b ? LOW : HIGH);
}

// MERGE: door control belongs to the existing code (servo etc.). Stubs only print here.
void keepDoorClosed() { Serial.println("ACTION: keep door closed, report target to Pi"); }
void releaseAnimal() { Serial.println("ACTION: open door to release"); }
void ignoreFalseTrigger() { Serial.println("ACTION: nothing (empty trap / false trigger)"); }

void onNanoResult(const nano_link::Result& r) {
  Serial.print("RESULT seq ");
  Serial.print(r.seq);
  Serial.print(' ');
  Serial.print(nano_link::labelName(r.label));
  Serial.print(" score ");
  Serial.print(r.targetScore, 3);
  Serial.print(" votes ");
  Serial.print(r.targetVotes);
  Serial.print('/');
  Serial.print(r.shots);
  Serial.print(r.requested ? " (requested, " : " (unrequested, ");
  Serial.print(r.elapsedMs);
  Serial.println(" ms)");

  switch (r.label) {
    case nano_link::Label::TargetRodent:
      showColor(true, false, false);
      keepDoorClosed();
      break;
    case nano_link::Label::NonTarget:
      showColor(false, true, false);
      releaseAnimal();
      // ROADMAP 5-5: after the animal has left and the door is reset, take a new baseline:
      //   nanoLink.requestBaseline();   (only when the trap is empty)
      break;
    case nano_link::Label::Empty:
      showColor(false, false, true);
      ignoreFalseTrigger();
      break;
    case nano_link::Label::BaselineSet:
    case nano_link::Label::BaselineCleared:
      showColor(true, true, true);
      break;
    case nano_link::Label::BaselineRefreshed:
      Serial.println(r.targetVotes ? "REFRESH: baseline updated" : "REFRESH: kept (something differs)");
      break;
    case nano_link::Label::Timeout:
    default:
      Serial.println("WARN: no valid reply from the Nano; decide a safe default (e.g. retry once)");
      break;
  }
}

void onNanoState(bool connected) {
  Serial.println(connected ? "NANO: connected" : "NANO: disconnected, scanning...");
  if (!connected) showColor(false, false, false);
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_RED, OUTPUT);
  pinMode(LED_GREEN, OUTPUT);
  pinMode(LED_BLUE, OUTPUT);
  showColor(false, false, false);
  pinMode(ENTRY_PIN, INPUT_PULLUP);
  if (!nanoLink.begin(onNanoResult, onNanoState)) {
    Serial.println("ERROR: BLE.begin() failed");
  } else {
    Serial.println("NANO: scanning for RatTrap-Nano...");
  }
}

void loop() {
  nanoLink.update();  // MERGE: keep this call in the existing loop(); avoid long delay() calls

  // Entry sensor (MERGE: use the real sensor). Falling edge = something entered.
  static int lastEntry = HIGH;
  static unsigned long lastEdge = 0;
  int entry = digitalRead(ENTRY_PIN);
  if (entry == LOW && lastEntry == HIGH && millis() - lastEdge > ENTRY_DEBOUNCE_MS) {
    lastEdge = millis();
    if (!nanoLink.requestVote(VOTE_SHOTS)) Serial.println("ENTRY: ignored (Nano not connected or busy)");
    else { Serial.println("ENTRY: vote requested"); lastNanoRequest = millis(); }
  }
  lastEntry = entry;

  // Periodic baseline refresh while nothing happens (MERGE: skip it while people handle the trap).
  if (nanoLink.connected() && !nanoLink.busy() && millis() - lastNanoRequest > REFRESH_EVERY_MS) {
    if (nanoLink.requestRefresh()) Serial.println("REFRESH: requested");
    lastNanoRequest = millis();
  }

  // Serial test commands.
  if (Serial.available()) {
    char c = Serial.read();
    bool ok = true;
    if (c == 'v') ok = nanoLink.requestVote(VOTE_SHOTS);
    else if (c == 'b') ok = nanoLink.requestBaseline();
    else if (c == 'x') ok = nanoLink.clearBaseline();
    else if (c == 'r') ok = nanoLink.requestRefresh();
    else return;
    Serial.println(ok ? "REQUEST sent" : "REQUEST refused (not connected or busy)");
    if (ok) lastNanoRequest = millis();
  }
}
