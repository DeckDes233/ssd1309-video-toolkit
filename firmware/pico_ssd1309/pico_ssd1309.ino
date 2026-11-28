#include <Arduino.h>
#include <SPI.h>
#include <U8g2lib.h>

namespace {
constexpr uint32_t kBaud = 460800;
constexpr unsigned long kFrameGapMs = 28;
constexpr size_t kFrameBytes = 128 * 64 / 8;
constexpr uint8_t kHeaderFirst = 0xA5;
constexpr uint8_t kHeaderSecond = 0x5A;
constexpr uint8_t kCs = 17;
constexpr uint8_t kSck = 18;
constexpr uint8_t kMosi = 19;
constexpr uint8_t kDc = 20;
constexpr uint8_t kReset = 21;

U8G2_SSD1309_128X64_NONAME0_F_4W_HW_SPI display(U8G2_R0, kCs, kDc, kReset);

enum class Receive { FirstHeader, SecondHeader, Payload };
Receive state = Receive::FirstHeader;
size_t received = 0;
unsigned long lastByteAt = 0;

void acceptByte(uint8_t value) {
  switch (state) {
    case Receive::FirstHeader:
      if (value == kHeaderFirst) {
        state = Receive::SecondHeader;
      }
      break;
    case Receive::SecondHeader:
      if (value == kHeaderSecond) {
        received = 0;
        state = Receive::Payload;
      } else if (value != kHeaderFirst) {
        state = Receive::FirstHeader;
      }
      break;
    case Receive::Payload:
      display.getBufferPtr()[received++] = value;
      if (received == kFrameBytes) {
        display.sendBuffer();
        state = Receive::FirstHeader;
      }
      break;
  }
}
}  // namespace

void setup() {
  SPI.setSCK(kSck);
  SPI.setTX(kMosi);
  display.begin();
  display.clearBuffer();
  display.sendBuffer();
  Serial.begin(kBaud);
}

void loop() {
  if (state != Receive::FirstHeader && millis() - lastByteAt >= kFrameGapMs) {
    state = Receive::FirstHeader;
  }
  while (Serial.available()) {
    int value = Serial.read();
    if (value < 0) {
      break;
    }
    lastByteAt = millis();
    acceptByte(static_cast<uint8_t>(value));
  }
}
