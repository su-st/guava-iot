#pragma once
#include "control.hpp"

namespace guava {
// 核心只產生狀態轉換。傳輸端以 device_id、boot_id 與 serial 組成 event_id。
struct Incident {
    uint64_t serial=0;
    int64_t started=0;
    bool timed=false;
};
struct Transition {
    Incident incident;
    const char* type;
    const char* phase;
    const char* severity;
    const char* reason;
    unsigned revision;
};

struct FeedbackPolicy {
    int timeout_s;
    int max_age_s;
};

class Monitor {
    State state_;
    uint64_t sequence_=0;
    struct Definition { unsigned bit; const char* name; const char* reason; };
    static constexpr unsigned fault_count=6;
    Incident open_[fault_count]{};
    Incident action_{};
    int64_t changed_ms_=-1, mismatch_since_=-1;
    bool watching_=false;

    Incident begin(const Input& i) {
        return {++sequence_, i.clock ? i.now : 0, i.clock};
    }

    // 只接受這次命令之後的光學樣本。逾時前未知不算確認，也不反覆致動。
    bool overdue(Input& i, const FeedbackPolicy& limits) {
        if (!watching_) return false;
        const auto ms=i.mono*1000;
        const auto& sample=i.frame.lamp;
        if (sample.health!=Health::Valid || sample.sampled_ms<=changed_ms_ ||
            sample.sampled_ms>ms || ms-sample.sampled_ms>int64_t(limits.max_age_s)*1000)
            i.frame.feedback=Feedback::Unknown;
        const auto expected=state_.on ? Feedback::On : Feedback::Off;
        if (i.frame.feedback==expected) {
            mismatch_since_=-1;
            return false;
        }
        if (mismatch_since_<0) mismatch_since_=i.mono;
        return i.mono-mismatch_since_>=limits.timeout_s;
    }

public:
    explicit Monitor(State initial={}) : state_(initial) {}
    const State& state() const { return state_; }
    template<class Visit>
    void visitActive(Visit visit) const {
        if (action_.serial) visit(action_.serial);
        for (const auto& item:open_) if (item.serial) visit(item.serial);
    }

    // 由呼叫端供應已核驗的排程與命令，回傳目標；不接觸 GPIO 或網路。
    template<class Emit>
    Decision update(Input& i, const Policy& policy, const FeedbackPolicy& limits, Emit emit) {
        const bool previous=state_.on;
        const bool bad_limits=limits.timeout_s<=0 || limits.max_age_s<=0;
        if (bad_limits) state_.locked=true;
        i.feedback_due=overdue(i,limits);
        auto result=step(state_,i,policy);
        const bool changed=previous!=result.on;
        const char* lamp_reason=bad_limits ? "FEEDBACK_POLICY_INVALID" :
            (i.frame.feedback==Feedback::Unknown || i.frame.feedback==Feedback::Pending)
            ? "FEEDBACK_UNCONFIRMED" : "FEEDBACK_MISMATCH";
        const bool match=i.frame.feedback==(previous ? Feedback::On : Feedback::Off);
        if (action_.serial && (i.feedback_due || changed || match)) {
            const bool ok=!i.feedback_due && match;
            // 起點無可信時間時，不能補造跨校時修訂的 started_at。
            if (!i.clock || (action_.timed && i.now>=action_.started))
                emit(Transition{action_,previous?"LAMP_ON":"LAMP_OFF",
                    ok?"CONFIRMED":"FAILED",ok?"INFO":"WARNING",
                    ok?"OPTICAL_MATCH":i.feedback_due?lamp_reason:"SUPERSEDED",2});
            action_={};
        }
        const Definition definitions[fault_count]={
            {Ambient,"AMBIENT_FAULT","AMBIENT_UNAVAILABLE"},
            {Lamp,"LAMP_FAULT",lamp_reason},
            {Time,"TIME_FAULT","CLOCK_INVALID"},
            {Offline,"OFFLINE","LINK_DOWN"},
            {Official,"CWA_FAULT","CWA_UNAVAILABLE"},
            {Schedule,"SCHEDULE_FAULT","NO_USABLE_PAIR"}
        };
        for (unsigned n=0;n<fault_count;++n) {
            const auto& fault=definitions[n];
            auto& slot=open_[n];
            if (result.opened & fault.bit) {
                slot=begin(i);
                const bool critical=fault.bit==Lamp || fault.bit==Time || fault.bit==Schedule;
                emit(Transition{slot,fault.name,critical?"FAILED":"DEGRADED",
                                critical?"CRITICAL":"WARNING",fault.reason,1});
            }
            if (result.cleared & fault.bit) {
                // 缺少可信起點／結束時間時，僅保留 cleared 位元，交由人工對帳。
                if (slot.serial && slot.timed && i.clock && i.now>=slot.started)
                    emit(Transition{slot,fault.name,"RECOVERED","RECOVERY","CLEARED",2});
                slot={};
            }
        }
        if (changed) {
            changed_ms_=i.mono*1000;
            mismatch_since_=i.mono;
            watching_=true;
            action_=begin(i);
            const char* why=state_.locked?"SAFETY_LOCK":!i.clock?"CLOCK_INVALID":
                (state_.faults & Schedule)?"NO_USABLE_PAIR":
                state_.manual!=Operation::None?"MANUAL":
                state_.ambient_failed?"CWA_S0":
                result.on?"DARK_CONFIRMED":state_.high_confirmed?"BRIGHT_CONFIRMED":"AUTO_OFF";
            emit(Transition{action_,result.on?"LAMP_ON":"LAMP_OFF","REQUESTED","INFO",why,1});
        }
        return result;
    }
};
}
