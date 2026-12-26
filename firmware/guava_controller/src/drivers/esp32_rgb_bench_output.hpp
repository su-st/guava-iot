#pragma once
#include "lamp_driver.hpp"
#include <Arduino.h>

namespace guava {

// 僅已測共陽極 RGB 綠色腳，3.3 V、串 330Ω、GPIO18。
// GPIO25/WS2812 未核准，完全不操作。不代表復位期間外部硬體安全已驗收。
class Esp32RgbBenchOutput final : public LampOutput {
    bool ready_ = false;
public:
    bool beginOff() override {
        if (ready_) return true;
        digitalWrite(18, HIGH); // 先將輸出鎖存設為 OFF
        pinMode(18, OUTPUT);
        digitalWrite(18, HIGH);
        ready_ = true;
        return true; // 只表示指令已執行；不能保證實際發光
    }
    bool write(bool on) override {
        if (!ready_) return false;
        digitalWrite(18, on ? LOW : HIGH);
        return true;
    }
};

}
