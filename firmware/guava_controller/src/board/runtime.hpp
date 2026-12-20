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

template<class Store>
class Runtime {
    Hardware& hw;
    Store& store;
    LocalClock clock;
    Planner planner;
    Policy policy;
    FeedbackPolicy feedback;
    Monitor monitor;
    uint64_t id=0;
    int64_t last=-1;
    bool stopped=false, target=false, loaded=false;
public:
    Runtime(Hardware& h,Store& s,ClockPolicy c,NightPolicy n,Policy p,FeedbackPolicy f)
        : hw(h),store(s),clock(c),planner(n),policy(p),feedback(f),monitor(s) {}

    bool begin() {
        if (!id) stopped=!hw.requestLamp(false,++id);
        return !stopped;
    }
    bool blocked() const { return stopped || monitor.state().locked; }
    bool requested() const { return target; }
    int64_t version() const { return planner.version(); }

    // 只接已驗證的同步秒與 Snapshot。原始 MQTT 不得直接進入控制。
    template<class Emit>
    bool cycle(int64_t ms,int64_t sync,bool online,const Snapshot* schedule,Emit emit) {
        if (!id) return false;
        if (ms<0 || ms<last) stopped=true;
        last=ms;
        if (stopped) {
            // 驅動拒絕或時間倒退後只重試 OFF，保持故障鎖。
            if (hw.requestLamp(false,++id)) target=false;
            hw.render({{},false,target,"DRIVER_OR_TIME_LOCK"});
            return false;
        }
        Input i{};
        i.mono=ms/1000;
        i.online=online;
        const auto now=clock.read(i.mono,sync);
        if (now && !loaded) {
            planner.reload(store,now);
            loaded=true;
        }
        if (now && schedule) planner.install(*schedule,now,store);
        // 核心以整秒檢查樣本時限。使用同一時間邊界，禁止將未來樣本倒填。
        const auto boundary=i.mono*1000;
        i.frame=hw.poll(boundary);
        i.frame.feedback=hw.tick(boundary);
        const SampleFrame raw=i.frame;
        const auto d=runPlan(monitor,i,now,planner.select(now),policy,feedback,emit);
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
        return true;
    }
};
}
