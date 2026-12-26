#pragma once
#include "lamp_driver.hpp"
#include <Arduino.h>

namespace guava {

// 單路 5V 光耦繼電器，GPIO25，只接低壓 LED 的 COM／NO 接點。
// 有效電位由 A 實測後傳入。重置期間 GPIO25 為高阻，須靠外部電阻維持不動作，此類別無法代替。
class Esp32RelayOutput final : public LampOutput {
    const int off_, on_;
    bool ready_ = false, released_ = false;
public:
    explicit Esp32RelayOutput(bool active_low)
        : off_(active_low ? HIGH : LOW), on_(active_low ? LOW : HIGH) {}
    bool beginOff() override {
        if (released_) return false;
        if (ready_) return true;
        digitalWrite(25, off_); // 先設輸出鎖存，再切成輸出，避免切換瞬間誤動作
        pinMode(25, OUTPUT);
        digitalWrite(25, off_);
        ready_ = true;
        return true; // 只表示指令已執行，不代表接點或燈的實際狀態
    }
    bool write(bool on) override {
        if (released_) return !on; // 已不驅動，OFF 視為受理，ON 一律拒絕
        if (!ready_) return false;
        digitalWrite(25, on ? on_ : off_);
        return true;
    }
    // 停止驅動 GPIO25，交由外部電阻決定。鎖定後仍判定亮燈時使用，重新上電前不可恢復。
    void release() {
        if (released_) return;
        released_ = true;
        pinMode(25, INPUT);
    }
    bool released() const { return released_; }
};

}
