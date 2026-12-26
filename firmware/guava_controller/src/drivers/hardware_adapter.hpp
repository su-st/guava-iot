#pragma once
#include "sensor_acquisition.hpp"
#include "lamp_driver.hpp"
#include "../display/oled_view.hpp"

namespace guava {

// hardware.hpp 的實作；所有物件與 clock 由 D 的入口組裝。
// 未在此啟動 GPIO、解除安全閘、決定開關燈或轉換 ADC 方向。
class HardwareAdapter final : public Hardware {
    SensorAcquisition acquisition_;
    LampDriver& lamp_;
    DisplayOutput& display_;

    static SensorProfile rawProfile(SensorProfile profile) {
        profile.ambient_direction = LightDirection::RawForCore;
        return profile;
    }

public:
    HardwareAdapter(SensorSource& source, SensorProfile profile,
                    AcquisitionTiming timing, LampDriver& lamp,
                    DisplayOutput& display)
        : acquisition_(source, rawProfile(profile), timing), lamp_(lamp), display_(display) {}

    // D 每輪先 refresh()，再以同時基、採樣完成後的 mono_ms 呼叫 poll。
    // 不在 poll 內再讀硬體或等待取樣。失敗由 D 保護流程處理。
    bool refresh() { return acquisition_.refresh(); }
    const RawSensorFrame& raw() const { return acquisition_.raw(); }

    SampleFrame poll(int64_t mono_ms) override {
        auto frame = acquisition_.poll(mono_ms);
        frame.feedback = lamp_.tick(mono_ms, acquisition_.raw(), frame);
        return frame;
    }

    bool requestLamp(bool target_on, uint64_t action_id) override {
        if (target_on && (!acquisition_.timingValid() || acquisition_.clockFault())) return false;
        return lamp_.requestLamp(target_on, action_id);
    }

    Feedback tick(int64_t mono_ms) override {
        return poll(mono_ms).feedback;
    }

    // 使用 D 的 View 快照，不以命令或 GPIO 推測光學狀態。
    void render(const View& view) override {
        display_.show(formatOledView(view));
    }
};

}
