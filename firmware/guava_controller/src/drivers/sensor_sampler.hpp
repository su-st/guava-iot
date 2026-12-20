#pragma once
#include "hardware.hpp"
#include <cmath>
#include <limits>

namespace guava {

// 必須由 A/B/D 核對後注入。預設值不會把未核定資料當作有效控制輸入。
// 時效由 D policy 提供，ADC 最大值與方向由已核對的板端設定提供。
// RawForCore：D 統一轉換方向，A 不再反轉；仍核對 ADC 範圍、時效與健康。
enum class LightDirection { Unconfirmed, BrighterHigher, BrighterLower, RawForCore };
struct SensorProfile {
    int adc_max = -1;
    LightDirection ambient_direction = LightDirection::Unconfirmed;
    int64_t adc_max_age_ms = 0;
    int64_t dht_max_age_ms = 0;
};

inline Sample noSensorSample() {
    return {std::numeric_limits<float>::quiet_NaN(), Health::Missing, 0};
}

// 這是 A 的原始讀值快照，不是 MQTT 契約。每個 Sample 的時間必須來自
// 實際採樣（或已知的診斷事件），不是 poll() 時間。未讀到的值以 Missing/NaN 表示。
struct RawSensorFrame {
    Sample ambient = noSensorSample();
    Sample lamp = noSensorSample();
    Sample soil = noSensorSample();
    Sample temperature = noSensorSample();
    Sample humidity = noSensorSample();
};

// 第一階段：只處理樣本與資料品質。實板採集端將完整原始快照傳進來。
// 此介面沒有 GPIO、燈控、OLED 或網路副作用。呼叫端負責排程與執行緒同步。
class SensorSampler {
    SensorProfile profile_;
    RawSensorFrame raw_{};

    static Sample checked(Sample s, int64_t now, int64_t age_limit) {
        if (s.health == Health::Missing) {
            s.value = std::numeric_limits<float>::quiet_NaN();
            return s;
        }
        // 明確的 Invalid/Stale 不能因為重新 poll 而恢復。
        if (s.health == Health::Invalid || s.health == Health::Stale) return s;
        if (!std::isfinite(s.value) || s.sampled_ms < 0 || now < 0 ||
            s.sampled_ms > now) {
            s.health = Health::Invalid;
        } else if (age_limit > 0 && now - s.sampled_ms > age_limit) {
            s.health = Health::Stale;
        } else if (age_limit <= 0 && s.health == Health::Valid) {
            s.health = Health::Suspect;
        }
        return s;
    }

    Sample adc(Sample s, int64_t now, bool ambient) const {
        s = checked(s, now, profile_.adc_max_age_ms);
        if (s.health == Health::Missing || s.health == Health::Invalid ||
            s.health == Health::Stale) return s;
        if (profile_.adc_max <= 0) {
            if (s.health == Health::Valid) s.health = Health::Suspect;
            return s;
        }
        const float adc_max = static_cast<float>(profile_.adc_max);
        if (s.value < 0 || s.value > adc_max ||
            std::floor(s.value) != s.value) {
            s.health = Health::Invalid;
            return s;
        }
        // 一次飽和只能標記可疑。浮接讀到一般 ADC 值仍不能證明線路正常。
        if ((s.value == 0 || s.value == adc_max) &&
            s.health == Health::Valid) s.health = Health::Suspect;
        if (ambient) {
            if (profile_.ambient_direction == LightDirection::Unconfirmed) {
                if (s.health == Health::Valid) s.health = Health::Suspect;
            } else if (profile_.ambient_direction == LightDirection::BrighterLower) {
                // 僅轉換交給控制核心的副本；raw_ 永遠保存原始 ADC。
                s.value = adc_max - s.value;
            }
        }
        return s;
    }

public:
    explicit SensorSampler(SensorProfile profile = {}) : profile_(profile) {}

    // 快照來自同一採集端，未更新的通道應連同原時間原樣傳入。
    void update(const RawSensorFrame& snapshot) { raw_ = snapshot; }
    const RawSensorFrame& raw() const { return raw_; }

    SampleFrame poll(int64_t mono_ms) const {
        auto humidity = checked(raw_.humidity, mono_ms, profile_.dht_max_age_ms);
        if ((humidity.health == Health::Valid || humidity.health == Health::Suspect ||
             humidity.health == Health::Recovering) &&
            (humidity.value < 0 || humidity.value > 100)) {
            humidity.health = Health::Invalid;
        }
        return {adc(raw_.ambient, mono_ms, true),
                adc(raw_.lamp, mono_ms, false),
                adc(raw_.soil, mono_ms, false),
                checked(raw_.temperature, mono_ms, profile_.dht_max_age_ms),
                humidity,
                Feedback::Unknown}; // 第一階段尚不提供獨立光學確認。
    }
};
}
