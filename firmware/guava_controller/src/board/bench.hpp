#pragma once
#include "session.hpp"
#include <hardware_adapter.hpp>
namespace guava::board {
// 完整委派 A 的 HardwareAdapter。D 只做致動隔離與同輪回饋共用。
class BenchHardware final : public Hardware {
    HardwareAdapter& adapter;
    bool attached=false;
    int64_t stamp=-1;
    Feedback last=Feedback::Unknown;
public:
    explicit BenchHardware(HardwareAdapter& a,bool outputAttached=false):adapter(a),attached(outputAttached) {}
    friend bool sensingOnly(const BenchHardware& hw) { return !hw.attached; }
    SampleFrame poll(int64_t ms) override {
        auto frame=adapter.poll(ms); // A 已於 poll 中使用本輪 raw、checked 呼叫 LampDriver::tick
        stamp=ms;
        last=frame.feedback;
        return frame;
    }
    bool requestLamp(bool on,uint64_t id) override {
        if (on) return false; // 待正式光學與負載驗收
        stamp=-1;
        return !attached || adapter.requestLamp(false,id);
    }
    Feedback tick(int64_t ms) override {
        return stamp>=0 && stamp==ms ? last : Feedback::Unknown;
    }
    void render(const View& view) override { adapter.render(view); }
};
}
