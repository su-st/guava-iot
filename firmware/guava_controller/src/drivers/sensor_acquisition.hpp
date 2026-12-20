#pragma once
#include "sensor_sampler.hpp"

namespace guava {

enum class AdcChannel { Ambient, Lamp, Soil };

struct DhtSamples {
    Sample temperature = noSensorSample();
    Sample humidity = noSensorSample();
};

// 採集來源持有實際採樣時間。同一開機期內，nowMs() 與 Sample 時間
// 必須使用 D 提供的同一單調時鐘（ms）；不得用 UTC 或 poll 時間代替。
struct SensorSource {
    virtual ~SensorSource() = default;
    virtual int64_t nowMs() = 0;
    virtual Sample readAdc(AdcChannel channel) = 0;
    virtual DhtSamples readDht() = 0;
};

struct AcquisitionTiming {
    int64_t adc_period_ms = 0; // 0 = 停用
    int64_t dht_period_ms = 0; // 0 = 停用；DHT11 原型至少 2500 ms
};

// 獨立採集排程；實體來源的讀取可能暫時阻塞，D 須測量最壞耗時。
// 不含 delay 或等待下一次採樣，不追趕漏掉的週期。由單一任務負責
// refresh/poll/raw，跨任務須由 D 提供同步。未呼叫 refresh 不會讀取硬體。
class SensorAcquisition {
    SensorSource& source_;
    AcquisitionTiming timing_;
    SensorSampler sampler_;
    RawSensorFrame raw_{};
    int64_t last_clock_ = -1;
    int64_t last_adc_ = -1;
    int64_t last_dht_ = -1;
    bool clock_fault_ = false;

    bool acceptClock(int64_t now) {
        if (now < 0 || (last_clock_ >= 0 && now < last_clock_)) {
            clock_fault_ = true;
            raw_ = RawSensorFrame{};
            sampler_.update(raw_);
            return false;
        }
        last_clock_ = now;
        return true;
    }

    static bool due(int64_t now, int64_t last, int64_t period) {
        return period > 0 && (last < 0 || now - last >= period);
    }

public:
    SensorAcquisition(SensorSource& source, SensorProfile profile = {},
                      AcquisitionTiming timing = {})
        : source_(source), timing_(timing), sampler_(profile) {}

    bool timingValid() const {
        return timing_.adc_period_ms >= 0 &&
               (timing_.dht_period_ms == 0 || timing_.dht_period_ms >= 2500);
    }

    // false = 設定無效或單調時鐘回退；不是某一感測器讀取失敗。
    // 各來源的健康狀態保存在 Sample 中，讀取失敗仍照排程更新。
    bool refresh() {
        if (!timingValid() || clock_fault_) return false;
        auto now = source_.nowMs();
        if (!acceptClock(now)) return false;
        if (due(now, last_adc_, timing_.adc_period_ms)) {
            raw_.ambient = source_.readAdc(AdcChannel::Ambient);
            raw_.lamp = source_.readAdc(AdcChannel::Lamp);
            raw_.soil = source_.readAdc(AdcChannel::Soil);
            now = source_.nowMs();
            if (!acceptClock(now)) return false;
            last_adc_ = now; // 從該批讀取結束計算間隔
        }
        if (due(now, last_dht_, timing_.dht_period_ms)) {
            const auto dht = source_.readDht();
            raw_.temperature = dht.temperature;
            raw_.humidity = dht.humidity;
            now = source_.nowMs();
            if (!acceptClock(now)) return false;
            last_dht_ = now;
        }
        sampler_.update(raw_);
        return true;
    }

    bool clockFault() const { return clock_fault_; }
    const RawSensorFrame& raw() const { return sampler_.raw(); }
    // D 傳入此輪 refresh 完成後、與來源相同時基的時間；不進行 I/O。
    SampleFrame poll(int64_t mono_ms) const { return sampler_.poll(mono_ms); }
};

}
