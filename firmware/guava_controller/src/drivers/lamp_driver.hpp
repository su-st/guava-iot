#pragma once
#include "lamp_optical.hpp"

namespace guava {

// true 表示輸出介面受理，不是光學確認。只有低壓 RGB adapter 目前可測。
struct LampOutput {
    virtual ~LampOutput() = default;
    virtual bool beginOff() = 0;
    virtual bool write(bool on) = 0;
};

class LampDriver {
    LampOutput& output_;
    int64_t (*clock_)();
    LampOptical optical_;
    bool begun_ = false, clock_fault_ = false;
    bool output_known_ = false, output_on_ = false;
    uint64_t last_id_ = 0;
    bool last_target_ = false, last_result_ = false;
    int64_t last_clock_ = -1;

    bool acceptClock(int64_t stamp) {
        if (stamp < 0 || (last_clock_ >= 0 && stamp < last_clock_)) clock_fault_ = true;
        if (clock_fault_) {
            optical_.afterCommand(-1);
            return false;
        }
        last_clock_ = stamp;
        return true;
    }
    int64_t now() const { return clock_ ? clock_() : -1; }

public:
    LampDriver(LampOutput& output, int64_t (*clock)(), OpticalProfile profile = {})
        : output_(output), clock_(clock), optical_(profile) {}

    // 獨立原型需要明示許可；正式啟動閘仍由 D 管理。
    bool begin(bool authorized = false) {
        if (!authorized) return false;
        if (begun_) return !clock_fault_ && output_known_;
        if (!output_.beginOff()) return false;
        begun_ = output_known_ = true;
        output_on_ = false;
        const auto stamp = now();
        if (!acceptClock(stamp)) return false;
        optical_.afterCommand(stamp);
        return true;
    }

    bool requestLamp(bool target_on, uint64_t action_id) {
        if (!begun_ || action_id == 0 || action_id < last_id_) return false;
        if (action_id == last_id_) return target_on == last_target_ && last_result_;
        // 受理或失敗的識別碼都記住，避免相同 ID 隱性重試。
        last_id_ = action_id;
        last_target_ = target_on;
        last_result_ = false;
        const bool clock_ok = acceptClock(now());
        if (target_on && !clock_ok) return false;
        // 新 OFF 可立即中止正在等待亮燈證據的 ON。新 ID 同目標
        // 若已知輸出指令一致，不額外重寫 GPIO；仍更新證據世代。
        const bool ok = (output_known_ && output_on_ == target_on && clock_ok) ||
                        output_.write(target_on);
        output_known_ = ok;
        if (ok) output_on_ = target_on;
        const auto stamp = now();
        if (!acceptClock(stamp)) {
            // 時鐘在 ON 寫入後失效，嘗試恢復安全 OFF；不宣稱已熄滅。
            if (target_on && ok) {
                output_known_ = output_.write(false);
                if (output_known_) output_on_ = false;
            }
            last_result_ = !target_on && ok;
            return last_result_;
        }
        optical_.afterCommand(stamp);
        last_result_ = ok;
        return ok;
    }

    Feedback tick(int64_t mono_ms, const RawSensorFrame& raw, const SampleFrame& checked) {
        if (!begun_ || !acceptClock(mono_ms)) return Feedback::Unknown;
        return optical_.observe(mono_ms, raw, checked);
    }
    Feedback latest() const { return optical_.latest(); }
    bool clockFault() const { return clock_fault_; }
};

}
