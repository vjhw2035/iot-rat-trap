#include <SPI.h>

// Arducam Mega SPI protocol, matching Arducam_Mega 3.0.0.
// No camera SDK calls: no unbounded camera-initialization wait.
const int CAMERA_CS = 10;
const uint8_t SENSOR_ID_REGISTER = 0x40;
const uint8_t SENSOR_STATE_REGISTER = 0x44;

uint8_t readRegister(uint8_t address, uint32_t frequency) {
  SPI.beginTransaction(SPISettings(frequency, MSBFIRST, SPI_MODE0));
  digitalWrite(CAMERA_CS, LOW);
  SPI.transfer(address & 0x7F);
  SPI.transfer(0x00);  // Mega register read requires one dummy byte.
  uint8_t value = SPI.transfer(0x00);
  digitalWrite(CAMERA_CS, HIGH);
  SPI.endTransaction();
  return value;
}

void printHexByte(uint8_t value) {
  Serial.print("0x");
  if (value < 16) Serial.print('0');
  Serial.print(value, HEX);
}

bool isMega3MP(uint8_t id) {
  return id == 0x82 || id == 0x84 || id == 0x86;
}

void diagnose() {
  Serial.println("\nDIAG: Mega SPI / CS=D10 / MODE0");
  Serial.println("Read-only test; no reset, capture or READY response.");
  const uint32_t frequencies[] = {100000, 1000000};
  bool stableAtAnySpeed = false;
  for (uint8_t speed = 0; speed < 2; ++speed) {
    uint8_t expectedId = 0;
    bool stable = true;
    Serial.print("SPI_HZ: ");
    Serial.println(frequencies[speed]);
    for (uint8_t sample = 0; sample < 5; ++sample) {
      uint8_t id = readRegister(SENSOR_ID_REGISTER, frequencies[speed]);
      uint8_t state = readRegister(SENSOR_STATE_REGISTER, frequencies[speed]);
      if (sample == 0) expectedId = id;
      if (id != expectedId || !isMega3MP(id)) stable = false;
      Serial.print("ID=");
      printHexByte(id);
      Serial.print(" STATE=");
      printHexByte(state);
      Serial.print(" SENSOR_IDLE=");
      Serial.println((state & 0x03) == 0x02 ? "YES" : "NO");
      delay(100);
    }
    stableAtAnySpeed |= stable;
    Serial.println(stable ? "ID_CHECK: STABLE_3MP" : "ID_CHECK: UNCONFIRMED");
  }
  Serial.println(stableAtAnySpeed
      ? "RESULT: 3MP ID observed consistently; initialization/capture still untested."
      : "RESULT: No stable 3MP ID. Check model, power, CS, SPI wires and contacts.");
  Serial.println("DIAG_DONE. Send D to repeat. Restore camera_capture.ino for photos.");
}

void setup() {
  pinMode(CAMERA_CS, OUTPUT);
  digitalWrite(CAMERA_CS, HIGH);
  SPI.begin();
  Serial.begin(115200);
  while (!Serial) delay(10);  // Wait for a person to open Serial Monitor.
  delay(500);
  diagnose();
}

void loop() {
  if (Serial.available()) {
    char command = Serial.read();
    if (command == 'D' || command == 'd') diagnose();
  }
}
