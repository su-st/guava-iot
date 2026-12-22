#pragma once
#include "session.hpp"
#include <hardware_adapter.hpp>
#include <algorithm>

namespace guava::board {
// 有人看管、只接低壓 LED 的展示站專用。正式站與唯讀站一律沿用 BenchHardware，不得引用此檔。
struct DemoGate {
    bool supervised=false;     // 現場有人看管
    bool lowVoltageOnly=false; // 繼電器只切換低壓 LED，未接市電或田區燈具
    bool bootOffVerified=false;// A 已完成冷上電與 EN 重置不誤動作測試
    int64_t maxOnMs=0;         // 單次最長亮燈，逾時停機鎖定
    static constexpr int64_t limitMs=30*60*1000;
    bool open() const {
        return supervised && lowVoltageOnly && bootOffVerified && maxOnMs>0 && maxOnMs<=limitMs;
    }
};
// 核心負責夜間、時間、排程、光照與鎖定。此層再要求命令當輪的獨立光學確認為 OFF。
class DemoHardware final : public Hardware {
    HardwareAdapter& adapter;
    const DemoGate gate;
    int64_t stamp=-1, now=-1, litSince=-1;
    Feedback last=Feedback::Unknown;
public:
    DemoHardware(HardwareAdapter& a,DemoGate g):adapter(a),gate(g) {}
    friend bool sensingOnly(const DemoHardware&) { return false; }
    SampleFrame poll(int64_t ms) override {
        auto frame=adapter.poll(ms);
        stamp=now=ms;
        last=frame.feedback;
        return frame;
    }
    bool requestLamp(bool on,uint64_t id) override {
        const bool confirmedOff=stamp>=0 && last==Feedback::Off;
        stamp=-1;
        if (!on) {
            const bool ok=adapter.requestLamp(false,id);
            if (ok) litSince=-1;
            return ok;
        }
        if (!gate.open() || !confirmedOff || litSince>=0) return false;
        if (!adapter.requestLamp(true,id)) return false;
        litSince=now;
        return true;
    }
    Feedback tick(int64_t ms) override { return stamp>=0 && stamp==ms ? last : Feedback::Unknown; }
    void render(const View& view) override { adapter.render(view); }
    // 本輪可受理的手動 ON 秒數。先扣除已連續亮燈時間並留餘裕，讓租期一定早於上限鎖定到期。
    static constexpr int64_t marginS=5;
    int64_t manualSeconds(int64_t ms,int64_t cap) const {
        const auto left=(gate.maxOnMs-(litSince>=0?ms-litSince:0))/1000-marginS;
        return std::max<int64_t>(0,std::min(cap,left));
    }
    // 由主迴圈每輪檢查。成立即呼叫 Runtime::inhibit()，關燈並鎖到重新上電。
    bool overtime(int64_t ms) const { return litSince>=0 && ms-litSince>=gate.maxOnMs; }
};
}
