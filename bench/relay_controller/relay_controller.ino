// ESP32-S3 bench only. GPIO4 drives an external NPN, never a relay coil.
// The normally closed contact supplies the target. HIGH requests a power cut.
#include <Arduino.h>
#include <string.h>

constexpr int DRIVE = 4;
constexpr unsigned long CUT_MS = 2000;
constexpr unsigned long BOOT_MS = 10000;
static char line[24];
static unsigned used;
static bool overflowed;

void setup() {
  pinMode(DRIVE, OUTPUT);
  digitalWrite(DRIVE, LOW);
  Serial.begin(115200);
}

void loop() {
  if (!Serial.available()) return;
  int c = Serial.read();
  if (c == '\n') {
    line[used] = 0;
    if (!overflowed && !strcmp(line, "ID?")) {
      Serial.println("F411-RELAY-1");
    } else if (!overflowed && !strcmp(line, "CYCLE 2000")) {
      Serial.println("CUT REQUESTED");
      digitalWrite(DRIVE, HIGH);
      delay(CUT_MS);
      digitalWrite(DRIVE, LOW);
      delay(BOOT_MS);
      // Discard commands queued while busy. No automatic replay.
      while (Serial.available()) Serial.read();
      Serial.println("SEQUENCE ENDED");
    } else {
      Serial.println("INVALID");
    }
    used = 0;
    overflowed = false;
  } else if (c < 32 || c > 126 || used >= sizeof(line) - 1) {
    overflowed = true;
  } else {
    line[used++] = char(c);
  }
}
