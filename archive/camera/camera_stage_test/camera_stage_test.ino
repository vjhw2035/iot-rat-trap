// Arducam Mega 3MP stage test: SPI only (no SDK), every wait has a timeout.
// Send 'T' over serial (115200) to run. Wiring: SCK D13, MISO D12, MOSI D11, CS D10, VCC 3.3V.
#include <SPI.h>

const int CS = 10;
uint32_t spiHz = 1000000;

uint8_t rd(uint8_t a) {
  SPI.beginTransaction(SPISettings(spiHz, MSBFIRST, SPI_MODE0));
  digitalWrite(CS, LOW);
  SPI.transfer(a & 0x7F);
  SPI.transfer(0);
  uint8_t v = SPI.transfer(0);
  digitalWrite(CS, HIGH);
  SPI.endTransaction();
  return v;
}

void wr(uint8_t a, uint8_t v) {
  SPI.beginTransaction(SPISettings(spiHz, MSBFIRST, SPI_MODE0));
  digitalWrite(CS, LOW);
  SPI.transfer(a | 0x80);
  SPI.transfer(v);
  digitalWrite(CS, HIGH);
  SPI.endTransaction();
}

long waitIdle(uint32_t limitMs) {  // ms until (0x44 & 3) == 2, -1 on timeout
  uint32_t t = millis();
  while ((rd(0x44) & 0x03) != 0x02) {
    if (millis() - t > limitMs) return -1;
  }
  return millis() - t;
}

void spiRead(uint32_t hz) {
  spiHz = hz;
  int ok = 0, zero = 0, ff = 0, other = 0;
  uint8_t lastOther = 0;
  for (int i = 0; i < 200; i++) {
    uint8_t v = rd(0x40);
    if (v == 0x84) ok++;
    else if (v == 0x00) zero++;
    else if (v == 0xFF) ff++;
    else { other++; lastOther = v; }
  }
  Serial.print("S1 SPI read ID x200 @"); Serial.print(hz / 1000); Serial.print("kHz: ok "); Serial.print(ok);
  Serial.print(", 0x00 "); Serial.print(zero); Serial.print(", 0xFF "); Serial.print(ff);
  Serial.print(", other "); Serial.print(other);
  if (other) { Serial.print(" (e.g. 0x"); Serial.print(lastOther, HEX); Serial.print(")"); }
  Serial.println(ok == 200 ? "  -> PASS" : "  -> FAIL");
}

bool capture(uint8_t fmt, uint32_t expectMin, uint32_t expectMax, const char* name) {
  spiHz = 1000000;
  wr(0x20, fmt); long a = waitIdle(2000);
  wr(0x21, 0x00 | 0x01); long b = waitIdle(2000);  // QVGA (legacy code 0x01 for 3MP_2)
  Serial.print("S3 "); Serial.print(name); Serial.print(" set format/size: idle after "); Serial.print(a);
  Serial.print(" / "); Serial.print(b); Serial.println(" ms (-1 = timeout)");
  bool allOk = true;
  for (int n = 0; n < 3; n++) {
    wr(0x04, 0x01);  // clear done flag
    wr(0x04, 0x02);  // start
    uint32_t t = millis();
    uint8_t s = 0, seen = 0;
    while (((s = rd(0x44)) & 0x04) == 0) {
      seen |= s;
      if (millis() - t > 3000) break;
    }
    uint32_t ms = millis() - t;
    bool done = s & 0x04;
    uint32_t len = ((uint32_t)rd(0x47) << 16 | (uint32_t)rd(0x46) << 8 | rd(0x45)) & 0xFFFFFF;
    Serial.print("S4 "); Serial.print(name); Serial.print(" capture "); Serial.print(n + 1);
    Serial.print(": "); Serial.print(done ? "done" : "TIMEOUT"); Serial.print(" in "); Serial.print(ms);
    Serial.print(" ms, state bits seen 0x"); Serial.print(seen, HEX); Serial.print(", FIFO length ");
    Serial.print(len); Serial.print(" (expect "); Serial.print(expectMin); Serial.print("-"); Serial.print(expectMax); Serial.print(")");
    bool lenOk = done && len >= expectMin && len <= expectMax;
    if (!lenOk) { Serial.println("  -> FAIL"); allOk = false; continue; }
    // S5: read FIFO (burst) at 4 MHz, check JPEG markers or just count bytes.
    spiHz = 4000000;
    SPI.beginTransaction(SPISettings(spiHz, MSBFIRST, SPI_MODE0));
    digitalWrite(CS, LOW);
    SPI.transfer(0x3C);
    SPI.transfer(0);
    uint8_t first[4];
    uint8_t prev = 0;
    bool eoi = false;
    uint32_t ffs = 0;
    for (uint32_t i = 0; i < len; i++) {
      uint8_t v = SPI.transfer(0);
      if (i < 4) first[i] = v;
      if (v == 0xFF) ffs++;
      if (prev == 0xFF && v == 0xD9) eoi = true;
      prev = v;
    }
    digitalWrite(CS, HIGH);
    SPI.endTransaction();
    spiHz = 1000000;
    Serial.print("  first bytes "); for (int i = 0; i < 4; i++) { Serial.print(first[i], HEX); Serial.print(' '); }
    if (fmt == 0x01) {
      bool soi = first[0] == 0xFF && first[1] == 0xD8;
      Serial.print(soi ? "SOI ok" : "SOI BAD"); Serial.print(eoi ? ", EOI ok" : ", EOI missing");
      Serial.println(soi && eoi ? "  -> PASS" : "  -> FAIL");
      if (!(soi && eoi)) allOk = false;
    } else {
      Serial.print("0xFF bytes "); Serial.print(ffs); Serial.print("/"); Serial.print(len);
      bool flat = ffs == len;
      Serial.println(flat ? "  -> FAIL (all 0xFF: no data)" : "  -> PASS");
      if (flat) allOk = false;
    }
  }
  return allOk;
}

void runTest() {
  Serial.println("=== camera stage test ===");
  spiRead(100000);
  spiRead(1000000);
  spiRead(4000000);
  spiHz = 1000000;
  Serial.print("S2 version regs: year "); Serial.print(rd(0x41) & 0x3F); Serial.print(" month "); Serial.print(rd(0x42) & 0x0F);
  Serial.print(" day "); Serial.print(rd(0x43) & 0x1F); Serial.print(" fpga 0x"); Serial.print(rd(0x49), HEX);
  Serial.print(" state 0x"); Serial.println(rd(0x44), HEX);
  wr(0x07, 0x40);  // sensor reset (as SDK begin)
  long r = waitIdle(3000);
  Serial.print("S2 sensor reset: idle after "); Serial.print(r); Serial.println(r < 0 ? " ms -> FAIL (sensor/I2C side not answering)" : " ms -> PASS");
  delay(100);
  bool jpg = capture(0x01, 2000, 60000, "JPEG");
  bool raw = capture(0x02, 153600, 153600, "RGB565");
  Serial.print("RESULT: JPEG "); Serial.print(jpg ? "PASS" : "FAIL"); Serial.print(", RGB565 "); Serial.println(raw ? "PASS" : "FAIL");
  Serial.println("=== end ===");
}

void setup() {
  pinMode(CS, OUTPUT);
  digitalWrite(CS, HIGH);
  Serial.begin(115200);
  SPI.begin();
}

void loop() {
  if (Serial.available()) {
    char c = Serial.read();
    if (c == 'T' || c == 't') runTest();
  }
}
