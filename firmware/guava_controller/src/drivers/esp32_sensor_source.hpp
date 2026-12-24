#pragma once
#include "sensor_acquisition.hpp"
#include <Arduino.h>
#include <DHT.h>

namespace guava {

// 已實測的 NodeMCU-32S 原型接線，非核准正式 board 設定。
// 只處理三路 ADC 與 DHT11；不存取 GPIO18/25、OLED、網路或正式安全閘。
class Esp32SensorSource final : public SensorSource {
    int64_t (*clock_ms_)();
    DHT dht_{27, DHT11};
    bool ready_ = false;

    static Sample fromReading(float value, int64_t stamp) {
        if (!std::isfinite(value)) {
            auto missing = noSensorSample();
            missing.sampled_ms = stamp;
            return missing;
        }
        return {value, Health::Valid, stamp};
    }

public:
    // D 提供跨 millis 回繞後仍單調遞增的開機期時鐘。
    explicit Esp32SensorSource(int64_t (*clock_ms)()) : clock_ms_(clock_ms) {}

    // 預設禁止初始化。只供已核對的低壓桌面原型或 D 核准入口明示啟用；
    // 此參數不是正式硬體啟用鎖，D 保留原安全閘。
    bool begin(bool bench_allowed = false) {
        if (!bench_allowed || !clock_ms_ || nowMs() < 0) return false;
        if (ready_) return true;
        analogReadResolution(12);
        dht_.begin();
        ready_ = true;
        return true;
    }

    int64_t nowMs() override { return clock_ms_ ? clock_ms_() : -1; }

    Sample readAdc(AdcChannel channel) override {
        if (!ready_) return noSensorSample();
        int pin;
        switch (channel) {
            case AdcChannel::Ambient: pin = 34; break;
            case AdcChannel::Lamp: pin = 35; break; // 原 GPIO33，2026-12-23 實板拔線讀值異常而改
            case AdcChannel::Soil: pin = 32; break;
            default: return noSensorSample();
        }
        const auto reading = analogRead(pin);
        // 浮接也可能回傳普通數值；不能將 ADC 值直接判定為斷線。
        // sampler 另核對範圍、方向、飽和與時效。
        return fromReading(static_cast<float>(reading), nowMs());
    }

    DhtSamples readDht() override {
        if (!ready_) return {};
        const float humidity = dht_.readHumidity();
        const float temperature = dht_.readTemperature();
        // 同一 DHT 讀取批次的完成時間；失敗的通道不保留舊值、不補零。
        const auto stamp = nowMs();
        return {fromReading(temperature, stamp), fromReading(humidity, stamp)};
    }
};

}
