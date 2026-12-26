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
    GuardStore* store_=nullptr;
    const char* boot_fault_=nullptr;
    uint64_t sequence_=0;
    struct Definition { unsigned bit; const char* name; const char* reason; };
    static constexpr unsigned fault_count=6;
    Incident open_[fault_count]{};
    Incident action_{};
    // 驅動在第一輪採樣之前明確要求 OFF。啟動時第一筆可用樣本可在單調時間 0。
    int64_t changed_ms_=-1, mismatch_since_=0;
    int64_t last_lamp_ms_=-1;
    Feedback last_feedback_=Feedback::Unknown;

    Incident begin(const Input& i) {
        return {++sequence_, i.clock ? i.now : 0, i.clock};
    }

    // 只接受這次命令之後的光學樣本。逾時前未知不算確認，也不反覆致動。
    bool overdue(Input& i, const FeedbackPolicy& limits) {
        const auto ms=i.sampleClock();
        const auto& sample=i.frame.lamp;
        const auto stamp=sample.sampled_ms;
        if (sample.health!=Health::Valid || stamp<=changed_ms_ || stamp>ms ||
            ms-stamp>int64_t(limits.max_age_s)*1000 || stamp<last_lamp_ms_) {
            i.frame.feedback=Feedback::Unknown;
        } else if (stamp==last_lamp_ms_) {
            // 同一筆新鮮讀值可維持已確認狀態，不能解除其後的不符或重新確認。
            if (i.frame.feedback!=last_feedback_ || mismatch_since_>=0)
                i.frame.feedback=Feedback::Unknown;
        } else {
            last_lamp_ms_=stamp;
            last_feedback_=i.frame.feedback;
        }
        const auto expected=state_.on ? Feedback::On : Feedback::Off;
        if (i.frame.feedback==expected) {
            const bool late=mismatch_since_>=0 &&
                sample.sampled_ms>(mismatch_since_+limits.timeout_s)*1000;
            mismatch_since_=-1;
            return late;
        }
        if (mismatch_since_<0) mismatch_since_=i.mono;
        return i.mono-mismatch_since_>=limits.timeout_s;
    }

public:
    explicit Monitor(State initial={}) : state_(initial) {}
    explicit Monitor(GuardStore& store,bool persist=true) : store_(persist?&store:nullptr) {
        auto record=checkpoint(state_);
        if (store.loadGuard(record)) {
            state_=restore(record);
            if (record.locked) boot_fault_="GUARD_LOCK_RESTORED";
        } else {
            // 保留損毀證據，禁止以新排程或本輪快照覆蓋。
            store_=nullptr;
            state_.locked=true;
            boot_fault_="GUARD_INVALID";
        }
    }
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
        // 只用於事件原因。開燈前低光早已成立，代表最後補齊的條件是日落時段。
        const bool was_dark=state_.low_confirmed;
        const bool was_manual=state_.manual!=Operation::None;
        const bool bad_limits=limits.timeout_s<=0 || limits.max_age_s<=0;
        // 唯讀站沒有 OFF 光學證據，不能偽造 Off 或解除既有鎖。
        if (i.no_output) i.frame.feedback=Feedback::Unknown;
        i.feedback_due=(!i.no_output || previous) && overdue(i,limits);
        const bool match=i.frame.feedback==(previous ? Feedback::On : Feedback::Off);
        i.off_unconfirmed=!previous && !match;
        // 先保存安全變更才交付輸出及事件。寫入失敗即捨棄本輪暫定結果。
        State next=state_;
        if (bad_limits || i.feedback_due) next.locked=true;
        auto result=step(next,i,policy);
        const auto record=checkpoint(next);
        const bool write_error=store_ && !(record==checkpoint(state_)) && !store_->saveGuard(record);
        if (write_error) {
            next=state_;
            next.locked=true;
            result=step(next,i,policy);
        }
        state_=next;
        const bool changed=previous!=result.on;
        const char* lamp_reason=boot_fault_ ? boot_fault_ :
            write_error ? "GUARD_WRITE_FAILED" :
            bad_limits ? "FEEDBACK_POLICY_INVALID" :
            (i.feedback_due && match) ? "FEEDBACK_LATE" :
            (i.frame.feedback==Feedback::Unknown || i.frame.feedback==Feedback::Pending)
            ? "FEEDBACK_UNCONFIRMED" : "FEEDBACK_MISMATCH";
        if (action_.serial && (i.feedback_due || changed || match)) {
            const bool ok=!i.feedback_due && match;
            // 起點無可信時間時，不能補造跨校時修訂的 started_at。
            if (!i.clock || (action_.timed && i.now>=action_.started))
                emit(Transition{action_,previous?"LAMP_ON":"LAMP_OFF",
                    ok?"CONFIRMED":"FAILED",ok?"INFO":"WARNING",
                    ok?"OPTICAL_MATCH":i.feedback_due?lamp_reason:"SUPERSEDED",2});
            action_={};
        }
        // 燈具保護緊接同輪動作失敗，主光故障仍獨立開案。
        const Definition definitions[fault_count]={
            {Lamp,"LAMP_FAULT",lamp_reason},
            {Ambient,"AMBIENT_FAULT","AMBIENT_UNAVAILABLE"},
            {Time,"TIME_FAULT","CLOCK_INVALID"},
            {Offline,"OFFLINE","LINK_DOWN"},
            {Official,"CWA_FAULT","CWA_UNAVAILABLE"},
            {Schedule,"SCHEDULE_FAULT","NO_USABLE_PAIR"}
        };
        for (unsigned n=0;n<fault_count;++n) {
            const auto& fault=definitions[n];
            auto& slot=open_[n];
            // 重啟只還原故障位元。首次可信觀察另開新案，不能回填失時案件的起點。
            const bool continuing=fault.bit==Ambient && (state_.faults & Ambient) &&
                                  !(result.opened & Ambient);
            const bool restored=continuing && !slot.serial;
            const bool resynced=continuing && slot.serial && !slot.timed && i.clock;
            if ((result.opened & fault.bit) || restored || resynced) {
                slot=begin(i);
                const bool critical=fault.bit==Lamp || fault.bit==Time || fault.bit==Schedule;
                emit(Transition{slot,fault.name,critical?"FAILED":"DEGRADED",
                                critical?"CRITICAL":"WARNING",
                                restored?"OBSERVED_AFTER_RESTART":
                                resynced?"OBSERVED_AFTER_SYNC":fault.reason,1});
            }
            if (result.cleared & fault.bit) {
                // 缺少可信起點／結束時間時，僅保留 cleared 位元，交由人工對帳。
                if (slot.serial && slot.timed && i.clock && i.now>=slot.started)
                    emit(Transition{slot,fault.name,"RECOVERED","RECOVERY","CLEARED",2});
                slot={};
            }
        }
        if (changed) {
            changed_ms_=i.sampleClock();
            mismatch_since_=i.mono;
            action_=begin(i);
            const char* why=state_.locked?"SAFETY_LOCK":!i.clock?"CLOCK_INVALID":
                (state_.faults & Schedule)?"NO_USABLE_PAIR":
                state_.manual!=Operation::None?"MANUAL":
                state_.ambient_failed?"CWA_S0":
                result.on?(was_dark?"SUNSET_REACHED":"DARK_CONFIRMED"):
                state_.high_confirmed?"BRIGHT_CONFIRMED":
                state_.closed?"CUTOFF_REACHED":was_manual?"MANUAL_ENDED":"AUTO_OFF";
            emit(Transition{action_,result.on?"LAMP_ON":"LAMP_OFF","REQUESTED","INFO",why,1});
        }
        return result;
    }
};
}
