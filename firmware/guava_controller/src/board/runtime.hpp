#pragma once
#include "../core/planner.hpp"

namespace guava::board {
// 僅限測試。重新建立 Runtime 並保留此物件可模擬重啟，不是 NVS。
struct MemoryStore final : GuardStore {
    GuardRecord guard=checkpoint(State{});
    CacheImage image{};
    bool saved=false, healthy=true;
    bool loadGuard(GuardRecord& out) override {
        if (!healthy) return false;
        out=guard;
        return true;
    }
    bool saveGuard(const GuardRecord& value) override {
        if (!healthy) return false;
        guard=value;
        return true;
    }
    bool read(CacheImage& out) const {
        if (!healthy || !saved) return false;
        out=image;
        return true;
    }
    bool replaceVerified(const CacheImage& next) {
        if (!healthy) return false;
        image=next;
        saved=true;
        return true;
    }
};

inline bool sensingOnly(const Hardware&) { return false; }
template<class Store>
class Runtime {
    Hardware& hw;
    const bool inputOnly;
    Store& store;
    LocalClock clock;
    Planner planner;
    Policy policy;
    FeedbackPolicy feedback;
    Monitor monitor;
    uint64_t id=0;
    int64_t last=-1;
    bool stopped=false, target=false, loaded=false, rejected=false;
    int64_t current=0;
    SampleFrame samples{};
    Decision result{false,"BLOCKED","NONE",0,0,false};
public:
    template<class Device>
    Runtime(Device& h,Store& s,ClockPolicy c,NightPolicy n,Policy p,FeedbackPolicy f)
        : Runtime(h,s,c,n,p,f,s) {}
    template<class Device>
    Runtime(Device& h,Store& s,ClockPolicy c,NightPolicy n,Policy p,FeedbackPolicy f,GuardStore& guards)
        : hw(h),inputOnly(sensingOnly(h)),store(s),clock(c),planner(n),policy(p),feedback(f),monitor(guards,!inputOnly) {}

    bool begin() {
        if (!id) stopped=!hw.requestLamp(false,++id);
        return !stopped;
    }
    bool readOnly() const { return inputOnly; }
    bool blocked() const { return stopped || monitor.state().locked; }
    void inhibit() { stopped=true; }
    bool requested() const { return target; }
    int64_t version() const { return planner.version(); }
    int64_t time() const { return current; }
    // 本輪校時被判為跳時或超出範圍。呼叫端應立即重新校時，不等下一個同步週期。
    bool timeRejected() const { return rejected; }
    const State& state() const { return monitor.state(); }
    const Decision& decision() const { return result; }
    const SampleFrame& frame() const { return samples; }
    Plan plan() const { return planner.select(current); }
    template<class Visit> void active(Visit visit) const { monitor.visitActive(visit); }

    // 只接已驗證的同步秒與 Snapshot。原始 MQTT 不得直接進入控制。
    template<class Emit>
    bool cycle(int64_t ms,int64_t sync,bool online,const Snapshot* schedule,Emit emit) {
        return cycle(ms,sync,online,schedule,emit,[](int64_t){ return Command{}; });
    }
    template<class Emit,class Next>
    bool cycle(int64_t ms,int64_t sync,bool online,const Snapshot* schedule,Emit emit,Next next) {
        result={false,"BLOCKED","NONE",0,0,false};
        current=0;
        rejected=false;
        if (!id) return false;
        if (ms<0 || ms<last) stopped=true;
        last=ms;
        auto safeOff=[&](const char* why) {
            // 驅動拒絕或時間倒退後只重試 OFF，保持故障鎖。
            if (hw.requestLamp(false,++id)) target=false;
            samples={}; // 停採後不可沿用舊的 VALID 樣本
            hw.render({{},false,target,why});
            return false;
        };
        if (stopped) return safeOff("DRIVER_OR_TIME_LOCK");
        Input i{};
        i.mono=ms/1000;
        i.online=online;
        const auto now=clock.read(i.mono,sync);
        current=now;
        rejected=sync && !now;
        i.cmd=next(now);
        if (stopped) return safeOff("COMMAND_GUARD");
        if (now && !loaded) {
            planner.reload(store,now);
            loaded=true;
        }
        if (now && schedule) planner.install(*schedule,now,store);
        // UTC 排程用秒，採集與光學回饋使用同一開機期的完整毫秒。
        i.mono_ms=ms;
        i.no_output=inputOnly;
        const auto boundary=ms;
        i.frame=hw.poll(boundary);
        i.frame.feedback=hw.tick(boundary);
        const SampleFrame raw=i.frame;
        const auto d=runPlan(monitor,i,now,planner.select(now),policy,feedback,emit);
        samples=raw;
        samples.feedback=i.frame.feedback;
        if (target!=d.on) {
            if (!hw.requestLamp(d.on,++id)) {
                stopped=true;
                if (hw.requestLamp(false,++id)) target=false;
                hw.render({raw,bool(now),target,"DRIVER_REJECTED"});
                return false;
            }
            target=d.on;
        }
        auto view=raw;
        view.feedback=i.frame.feedback;
        hw.render({view,bool(now),target,d.strategy});
        result=d;
        return true;
    }
};
}
