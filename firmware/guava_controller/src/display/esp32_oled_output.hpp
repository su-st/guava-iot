#pragma once
#include "oled_view.hpp"
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <cstring>

namespace guava {

// 目前只適用已測 3.3 V 四針 SSD1306 原型。不得對 5 V I2C 上拉使用。
// 初始化失敗不影響感測及燈具。實際 I2C 最壞耗時仍待板端量測。
class Esp32OledOutput final : public DisplayOutput {
    Adafruit_SSD1306 display_{128, 64, &Wire, -1};
    bool ready_ = false;
    bool has_frame_ = false;
    uint8_t address_ = 0;
    OledFrame last_{};

    static bool responds(uint8_t address) {
        Wire.beginTransmission(address);
        return Wire.endTransmission() == 0;
    }

public:
    bool begin(bool bench_allowed = false) {
        if (!bench_allowed) return false;
        if (ready_) return true;
        Wire.begin(21, 22);
        if (responds(0x3C)) address_ = 0x3C;
        else if (responds(0x3D)) address_ = 0x3D;
        else { address_ = 0; return false; }
        // Wire 已依核對的腳位初始化，不再由函式庫重啟匯流排。
        ready_ = display_.begin(SSD1306_SWITCHCAPVCC, address_, false, false);
        if (ready_) {
            display_.setTextSize(1);
            display_.setTextColor(SSD1306_WHITE);
            display_.setTextWrap(false);
        }
        has_frame_ = false;
        return ready_;
    }

    bool ready() const { return ready_; }
    uint8_t address() const { return address_; }

    void show(const OledFrame& frame) override {
        if (!ready_) return;
        // 相同畫面不重複送出。硬體失效不在此重新初始化或阻塞重試。
        if (has_frame_ && std::memcmp(last_.rows, frame.rows, sizeof frame.rows) == 0) return;
        if (!responds(address_)) {
            ready_ = false;
            return;
        }
        display_.clearDisplay();
        for (int row = 0; row < 8; ++row) {
            display_.setCursor(0, row * 8);
            display_.print(frame.rows[row]);
        }
        display_.display();
        // Adafruit display() 無傳輸成功回傳值，此處只記已嘗試送出。
        last_ = frame;
        has_frame_ = true;
    }
};

}
