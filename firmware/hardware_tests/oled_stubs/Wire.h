#pragma once
#include <cstdint>
// 只供桌面替身測試，不可用於 Arduino 燒錄。
inline struct FakeWire {
    int sda = -1, scl = -1, begins = 0;
    uint8_t responding = 0, target = 0;
    void begin(int a, int b) { sda = a; scl = b; ++begins; }
    void beginTransmission(uint8_t x) { target = x; }
    int endTransmission() { return responding && responding == target ? 0 : 4; }
} Wire;
