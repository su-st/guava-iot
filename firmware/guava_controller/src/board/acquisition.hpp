#pragma once
#include <sensor_acquisition.hpp>
namespace guava::board {
// A 的 poll 提供健康狀態；D 的 runPlan 只接原始 ADC，不能再次反轉已正規化值。
template<class Sampler>
SampleFrame rawFrame(const Sampler& source,int64_t ms) {
    auto frame=source.poll(ms);
    if (frame.ambient.health!=Health::Missing)
        frame.ambient.value=source.raw().ambient.value;
    return frame;
}
// 僅採集整合測試。沒有致動輸出、OLED 或光學確認。
struct ReadOnlyBench final : Hardware {
    SensorAcquisition& acquisition;
    explicit ReadOnlyBench(SensorAcquisition& a):acquisition(a) {}
    SampleFrame poll(int64_t ms) override { return rawFrame(acquisition,ms); }
    bool requestLamp(bool on,uint64_t) override { return !on; }
    Feedback tick(int64_t) override { return Feedback::Unknown; }
    void render(const View&) override {}
};
}
