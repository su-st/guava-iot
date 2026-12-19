#pragma once
#include "planner.hpp"

namespace guava {
struct Candidate {
    bool available;
    const char* decision;
    int64_t at;
    const char* reason;
};
struct Comparison { Candidate s1,s2; };
// 映射後的同尺度亮度。驗證、同步及污染判定由資料提供端明示。
struct Reference {
    Sample mapped;
    bool verified=false, synchronous=false, clean=false;
};
class Shadows {
    int64_t night_=0, start_=-1, last_=-1, first_=0, second_=0, version_=0;
    bool segment_=false, already_lit_=false, diverged_=false;
    float last_value_=0;
    bool conflicting_=false;
    // 資料中斷只清計時，已受燈光影響的同段樣本不可重新採信。
    void clearWindow() {
        night_=version_=first_=second_=0;
        start_=last_=-1;
        conflicting_=false;
    }
    Comparison reset(const char* decision,const char* reason) {
        clearWindow();
        Candidate result{false,decision,0,reason};
        return {result,result};
    }
public:
    // 在每個故障注入段獨立執行。不得取得驅動或改動正式狀態。
    Comparison evaluate(const Input& i,const Plan& p,const Policy& policy,
                        const Reference& b,bool injected,bool lamp_commanded,
                        int64_t hard_stop=0) {
        if (!injected) {
            *this=Shadows{};
            return reset("UNKNOWN","NOT_INJECTED");
        }
        const bool lit=lamp_commanded || i.frame.feedback==Feedback::On;
        if (!segment_) already_lit_=lit;
        segment_=true;
        diverged_|=lit;
        if (!i.clock || !p.cwa.usable(i.now)) return reset("UNKNOWN","NO_TIME_OR_CWA");
        if (night_!=p.night || version_!=p.settings_version) {
            clearWindow();
            night_=p.night;
            version_=p.settings_version;
        }
        const auto stop=hard_stop ? std::min(p.stop(),hard_stop) : p.stop();
        if (i.now>=stop) {
            clearWindow();
            Candidate off{true,"OFF",stop,"CUTOFF"};
            return {off,off};
        }
        const auto& f=p.settings.forecast;
        if (f.target!=p.night || !f.frozen || f.frozen>p.cwa.sunset ||
            !f.s1 || policy.dark<=0 || policy.gap<=0 ||
            !std::isfinite(f.offset_min) ||
            std::abs(double(f.dark-p.cwa.sunset)-60*f.offset_min)>0.001 ||
            f.s1!=std::max(p.cwa.sunset,f.dark+policy.dark) || f.s1>=stop)
            return reset("S0","NO_VALID_HISTORY");
        if (already_lit_) {
            Candidate unknown{false,"UNKNOWN",0,"ALREADY_LIT"};
            return {unknown,unknown};
        }
        if (!first_ && i.now>=f.s1) first_=i.now;
        Candidate s1=first_ ? Candidate{true,"ON",first_,"S1_READY"} :
                              Candidate{true,"OFF",0,"WAIT_S1"};
        const auto& sample=b.mapped;
        const auto ms=sample.sampled_ms;
        const auto gap=int64_t(policy.gap)*1000;
        const bool usable=!diverged_ && i.frame.feedback==Feedback::Off && b.verified &&
            b.synchronous && b.clean && sample.health==Health::Valid &&
            std::isfinite(sample.value) && sample.value>=p.settings.minimum &&
            sample.value<=p.settings.maximum && ms>=0 && ms>=last_ &&
            ms<=i.mono*1000 && i.mono*1000-ms<=gap;
        // 同時戳異值使該次證據失效，包含剛達標的樣本。重讀原值不能消除衝突。
        if (usable && ms==last_ && sample.value!=last_value_) {
            conflicting_=true;
            second_=0;
        }
        if (second_) return {s1,{true,"ON",second_,"B_DARK"}};
        if (!usable || (conflicting_ && ms==last_)) {
            start_=-1;
            return {s1,{false,"S0",0,"B_UNUSABLE"}};
        }
        if (ms>last_) {
            if (last_>=0 && ms-last_>gap) start_=-1;
            last_=ms;
            last_value_=sample.value;
            conflicting_=false;
            if (sample.value>=p.settings.low) start_=-1;
            else if (start_<0) start_=ms;
        }
        if (first_ && start_>=0 && ms-start_>=int64_t(policy.dark)*1000) {
            second_=i.now;
            return {s1,{true,"ON",second_,"B_DARK"}};
        }
        return {s1,{true,"OFF",0,first_?"WAIT_B":"WAIT_S1"}};
    }
};
}
