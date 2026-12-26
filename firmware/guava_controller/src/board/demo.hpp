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
// 只有正常上電（含按 EN，ESP32 回報為 POWERON）才可解除鎖定。看門狗、當機、欠壓、軟體重啟與不明原因一律維持關燈鎖定。
// 數值對應 esp_reset_reason_t，由韌體入口以 static_assert 核對。
constexpr int powerOnReset=1, externalReset=2;
constexpr bool cleanStart(int reason) { return reason==powerOnReset || reason==externalReset; }
// 核心負責夜間、時間、排程、光照與鎖定。此層再要求命令當輪的獨立光學確認為 OFF。
class DemoHardware final : public Hardware {
    HardwareAdapter& adapter;
    const DemoGate gate;
    LampOptical watch; // 停機後核心不再判讀回饋，改由此獨立觀察
    int64_t stamp=-1, now=-1, litSince=-1, lockedAt=-1;
    Feedback last=Feedback::Unknown;
public:
    DemoHardware(HardwareAdapter& a,DemoGate g,OpticalProfile p):adapter(a),gate(g),watch(p) {}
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
    // 鎖定並已命令 OFF 一秒後，燈旁仍持續判定亮。代表極性或接線不符，呼叫端須停止驅動 GPIO25。
    static constexpr int64_t graceMs=1000;
    bool litWhileLocked(int64_t ms,bool locked) {
        if (!locked) { lockedAt=-1; return false; }
        if (lockedAt<0) lockedAt=ms;
        if (ms-lockedAt<graceMs) { watch.afterCommand(ms); return false; }
        const auto frame=adapter.poll(ms);
        return watch.observe(ms,adapter.raw(),frame)==Feedback::On;
    }
};
}
