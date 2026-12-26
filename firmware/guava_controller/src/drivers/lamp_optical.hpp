#pragma once
#include "sensor_sampler.hpp"
#include <cmath>

namespace guava {

// 必須由獨立肉眼確認的亮、滅參考與外光條件建立。正式值待 A/B/D 核准。
// 兩個 lamp 原始 ADC 區間不可重疊；未核定設定一律 Unknown。
struct OpticalProfile {
    bool approved = false;
    int adc_max = 0;
    float ambient_min = -1, ambient_max = -1;
    float on_min = -1, on_max = -1;
    float off_min = -1, off_max = -1;
    int64_t settle_ms = -1, max_age_ms = 0, max_pair_skew_ms = -1, max_gap_ms = 0;
    unsigned required_samples = 0;
    // 只有燈旁感測器與 LED 以不透光套管罩在一起時才可啟用，亮滅判定不再要求環境光有效。
    // 必須同時提供實測的拔線最高讀值，兩個 lamp 區間都要高於它，避免把拔線當成亮燈。
    bool ambient_independent = false;
    float disconnected_max = -1;
};

class LampOptical {
    OpticalProfile profile_;
    int64_t command_ms_ = -1, last_lamp_ms_ = -1, last_ambient_ms_ = -1;
    float last_lamp_ = 0, last_ambient_ = 0;
    Feedback candidate_ = Feedback::Unknown, result_ = Feedback::Unknown;
    unsigned count_ = 0;

    bool band(float lo, float hi) const {
        return std::isfinite(lo) && std::isfinite(hi) &&
               lo > 0 && hi < static_cast<float>(profile_.adc_max) && lo <= hi;
    }
    static bool inside(float val, float lo, float hi) { return val >= lo && val <= hi; }

    bool sampleOK(const Sample& raw, const Sample& checked, int64_t now) const {
        return raw.health == Health::Valid && checked.health == Health::Valid &&
               raw.sampled_ms == checked.sampled_ms && raw.sampled_ms >= 0 &&
               raw.sampled_ms > command_ms_ && raw.sampled_ms <= now &&
               raw.sampled_ms - command_ms_ >= profile_.settle_ms &&
               now - raw.sampled_ms <= profile_.max_age_ms &&
               std::isfinite(raw.value) && raw.value > 0 &&
               raw.value < static_cast<float>(profile_.adc_max);
    }

    Feedback invalidate(Feedback value = Feedback::Unknown) {
        count_ = 0;
        candidate_ = Feedback::Unknown;
        result_ = value;
        return result_;
    }

public:
    explicit LampOptical(OpticalProfile profile = {}) : profile_(profile) {}

    bool profileValid() const {
        const auto& p = profile_;
        const bool reference = p.ambient_independent ?
            std::isfinite(p.disconnected_max) && p.disconnected_max >= 0 &&
                p.on_min > p.disconnected_max && p.off_min > p.disconnected_max :
            band(p.ambient_min, p.ambient_max);
        return p.approved && p.adc_max > 0 && reference && band(p.on_min, p.on_max) &&
               band(p.off_min, p.off_max) &&
               (p.on_max < p.off_min || p.off_max < p.on_min) &&
               p.settle_ms >= 0 && p.max_age_ms > 0 && p.max_gap_ms > 0 &&
               p.max_pair_skew_ms >= 0 && p.required_samples >= 2;
    }

    // 不接受命令前或穩定等待中的樣本。命令目標不傳入判定器。
    void afterCommand(int64_t stamp) {
        command_ms_ = stamp;
        last_lamp_ms_ = last_ambient_ms_ = -1;
        invalidate();
    }

    Feedback observe(int64_t now, const RawSensorFrame& raw, const SampleFrame& checked) {
        const auto& p = profile_;
        if (!profileValid() || command_ms_ < 0 || now < command_ms_) return invalidate();
        if (now - command_ms_ < p.settle_ms) return invalidate(Feedback::Pending);
        const auto& a = raw.ambient;
        const auto& l = raw.lamp;
        const bool paired = !p.ambient_independent;
        if ((paired && !sampleOK(a, checked.ambient, now)) || !sampleOK(l, checked.lamp, now))
            return invalidate();
        if (paired) {
            const auto skew = a.sampled_ms >= l.sampled_ms ?
                              a.sampled_ms - l.sampled_ms : l.sampled_ms - a.sampled_ms;
            if (skew > p.max_pair_skew_ms || a.sampled_ms < last_ambient_ms_) return invalidate();
        }
        if (l.sampled_ms < last_lamp_ms_) return invalidate();
        const bool same_lamp = l.sampled_ms == last_lamp_ms_;
        const bool same_ambient = paired && a.sampled_ms == last_ambient_ms_;
        if (same_lamp || same_ambient) {
            // 相同樣本不增加持續計數。同戳卻改值或半套更新均不確認。
            if (same_lamp && l.value == last_lamp_ &&
                (!paired || (same_ambient && a.value == last_ambient_))) return result_;
            return invalidate();
        }
        const auto gap = last_lamp_ms_ < 0 ? 0 : l.sampled_ms - last_lamp_ms_;
        last_ambient_ms_ = a.sampled_ms;
        last_lamp_ms_ = l.sampled_ms;
        last_ambient_ = a.value;
        last_lamp_ = l.value;
        if (paired && !inside(a.value, p.ambient_min, p.ambient_max)) return invalidate();
        Feedback evidence = Feedback::Unknown;
        if (inside(l.value, p.on_min, p.on_max)) evidence = Feedback::On;
        else if (inside(l.value, p.off_min, p.off_max)) evidence = Feedback::Off;
        if (evidence == Feedback::Unknown) return invalidate();
        if (candidate_ != evidence || gap > p.max_gap_ms) {
            candidate_ = evidence;
            count_ = 1;
        } else if (count_ < p.required_samples) {
            ++count_;
        }
        result_ = count_ >= p.required_samples ? evidence : Feedback::Pending;
        return result_;
    }
    Feedback latest() const { return result_; }
};

}
