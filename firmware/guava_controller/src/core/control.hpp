#pragma once
#include "hardware.hpp"
namespace guava {
// 絕對秒與單調秒分離。由呼叫者傳入同一晚的整對日出沒。
struct Window {
    int64_t sunset=0, cutoff=0, expires=0;
    bool valid=false;
    bool usable(int64_t t) const { return valid && sunset < cutoff && t < expires; }
    bool contains(int64_t t) const { return sunset <= t && t < cutoff; }
};
enum class Operation { None, Auto, On, Off };
struct Command {
    Operation op=Operation::None;
    int64_t expires=0, lease=0; // 僅接收已通過契約及去重的新命令
};
struct Input {
    int64_t now=0, mono=0;
    bool clock=false, online=false, feedback_due=false;
    Window field, cwa;
    SampleFrame frame;
    Command cmd;
};
struct Policy { float low, high; int dark, bright, gap, max_lease, recovery_samples=0; };
struct State {
    bool on=false, locked=false;
    int64_t dark_since=-1, bright_since=-1, last=-1, lease=0, until=0;
    Operation manual=Operation::None;
    unsigned faults=0;
    int64_t night_day=-1, hard_stop=0, last_seen_ms=-1;
    bool closed=false, ambient_failed=false;
    int good=0;
};
enum Fault : unsigned { Ambient=1, Lamp=2, Time=4, Offline=8, Official=16, Schedule=32 };
// 交給板端保存的安全狀態。只接受已驗證、同場域的紀錄，不保存開燈指令。
struct GuardRecord {
    int64_t night_day, hard_stop, off_until;
    bool closed, locked, ambient_failed;
};
inline GuardRecord checkpoint(const State& s) {
    return {s.night_day,s.hard_stop,s.manual==Operation::Off ? s.lease : 0,
            s.closed,s.locked,s.ambient_failed};
}
inline State restore(const GuardRecord& r) {
    State s{};
    s.night_day=r.night_day;
    s.hard_stop=r.hard_stop;
    s.closed=r.closed;
    s.locked=r.locked;
    s.ambient_failed=r.ambient_failed;
    if (s.ambient_failed) s.faults|=Ambient;
    if (r.off_until>0) {
        s.manual=Operation::Off;
        s.lease=r.off_until;
        s.until=-1; // 新開機首次可信時鐘建立新的單調上限
    }
    return s;
}
struct Decision {
    bool on;
    const char* strategy;
    const char* normal_source;
    unsigned opened, cleared;
};
struct Candidate { bool available=false; int64_t predicted=0; };
// TODO D 只讀影子分析，無致動通道
struct Candidates {
    virtual Candidate s1(const Input&) const = 0;
    virtual Candidate s2(const Input&) const = 0;
};
inline Decision step(State& s, const Input& i, const Policy& p) {
    bool field=i.field.usable(i.now), official=i.cwa.usable(i.now);
    const Window& normal=field ? i.field : i.cwa;
    auto health=i.frame.ambient.health;
    // Valid 由上游完成電氣診斷及新鮮度檢查。重複輪詢同一筆不可累計。
    const bool gap = s.last>=0 && (i.mono<s.last || i.mono-s.last>p.gap);
    const auto stamp=i.frame.ambient.sampled_ms;
    if (health!=Health::Valid || gap || !i.clock) s.good=0;
    if (health!=Health::Valid && health!=Health::Suspect) s.ambient_failed=true;
    if (i.clock && s.ambient_failed && health==Health::Valid && stamp>s.last_seen_ms &&
        stamp>=0 && stamp<=i.mono*1000 && i.mono*1000-stamp<=int64_t(p.gap)*1000 &&
        p.recovery_samples>=2) {
        if (s.last_seen_ms>=0 && stamp-s.last_seen_ms>int64_t(p.gap)*1000) s.good=0;
        if (++s.good>=p.recovery_samples) {
            s.ambient_failed=false;
            s.good=0;
        }
    }
    // 正常期與失時期間讀過的樣本也不能在恢復時重算。
    if (stamp>s.last_seen_ms && stamp<=i.mono*1000)
        s.last_seen_ms=stamp;
    bool failed=s.ambient_failed;
    bool suspect=health==Health::Suspect && !failed;
    const Window& window=failed ? i.cwa : normal;
    auto f=i.frame.feedback;
    if (i.feedback_due && f!=(s.on ? Feedback::On : Feedback::Off)) s.locked=true;
    unsigned old=s.faults;
    s.faults=(failed?Ambient:0u)|(s.locked?Lamp:0u)|(!i.clock?Time:0u)|
        (!i.online?Offline:0u)|(!official?Official:0u)|(!window.usable(i.now)?Schedule:0u);
    auto finish=[&](bool on,const char* strategy) {
        s.on=on;
        return Decision{on,strategy,field?"FIELD":official?"CWA":"NONE",
                        s.faults & ~old, old & ~s.faults};
    };
    if (i.mono < s.last || i.mono-s.last > p.gap || failed || suspect)
        s.dark_since=s.bright_since=-1;
    s.last=i.mono;
    // 使用臺灣當地日落日期作夜晚鍵。保留本夜最早已知截止，即使來源失效。
    const auto day=[](int64_t t){ return (t+8*3600)/86400; };
    const int64_t key=day(normal.sunset);
    const bool paired=!(field && official) || key==day(i.cwa.sunset);
    if (i.clock && (field || official) && paired && key>=s.night_day && (i.now>=normal.sunset || (official && i.now>=i.cwa.sunset))) {
        int64_t stop=normal.cutoff;
        if (official && i.cwa.cutoff<stop) stop=i.cwa.cutoff;
        if (key>s.night_day) {
            s.night_day=key;
            s.hard_stop=stop;
            s.closed=false;
        } else if (stop<s.hard_stop) s.hard_stop=stop;
    }
    if (i.clock && s.night_day>=0 && i.now>=s.hard_stop) s.closed=true;
    // 重啟後首次可信校時立即固定 OFF 上限，不等待排程恢復。
    if (i.clock && s.manual==Operation::Off && s.until<0) {
        const auto remaining=s.lease-i.now;
        if (remaining>p.max_lease) return finish(false,"BLOCKED");
        s.until=i.mono+(remaining>0 ? remaining : 0);
    }
    if (!i.clock || !paired || key<s.night_day || !window.usable(i.now) || s.locked || p.low>=p.high ||
        p.dark<=0 || p.bright<=0 || p.gap<=0 || p.max_lease<=0) {
        if (s.manual==Operation::On) s.manual=Operation::None;
        s.dark_since=s.bright_since=-1;
        return finish(false,"BLOCKED");
    }
    bool night=window.contains(i.now) && (key!=s.night_day || !s.closed);
    if (s.manual!=Operation::None && (i.mono>=s.until || i.now>=s.lease || (i.cmd.op==Operation::Auto && i.now<i.cmd.expires))) {
        s.on=false; // 回到自動時不可沿用手動開燈的狀態
        s.manual=Operation::None;
    }
    if ((i.cmd.op==Operation::Off || (i.cmd.op==Operation::On && night && s.manual!=Operation::Off)) &&
        i.now<i.cmd.expires && i.now<i.cmd.lease && i.cmd.lease-i.now<=p.max_lease) {
        s.manual=i.cmd.op;
        s.lease=i.cmd.lease;
        s.until=i.mono+(s.lease-i.now);
    }
    if (!night && s.manual==Operation::On) s.manual=Operation::None;
    if (s.manual!=Operation::None) {
        s.dark_since=s.bright_since=-1;
        return finish(s.manual==Operation::On,"MANUAL");
    }
    if (failed) return finish(night,"S0");
    if (suspect) return finish(night && s.on,"HOLD");
    float x=i.frame.ambient.value;
    if (x<p.low) {
        if (s.dark_since<0) s.dark_since=i.mono;
    } else s.dark_since=-1;
    if (x>p.high) {
        if (s.bright_since<0) s.bright_since=i.mono;
    } else s.bright_since=-1;
    bool dark=s.dark_since>=0 && i.mono-s.dark_since>=p.dark;
    bool bright=s.bright_since>=0 && i.mono-s.bright_since>=p.bright;
    return finish(night && (s.on ? !bright : dark),"NORMAL");
}
}
