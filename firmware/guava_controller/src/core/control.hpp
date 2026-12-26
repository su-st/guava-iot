#pragma once
#include "hardware.hpp"
#include <cmath>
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
    int64_t settings_version=0;
    bool off_unconfirmed=false;
    int64_t mono_ms=-1;
    bool no_output=false; // 僅用於無致動器的輸入站，強制停控
    int64_t sampleClock() const { return mono_ms<0 ? mono*1000 : mono_ms; }
};
struct Policy {
    float low, high;
    int dark, bright, gap, max_lease, recovery_samples=0;
    int suspect_s=0; // 未另指定時沿用最大可接受缺樣間隔
};
struct State {
    bool on=false, locked=false;
    int64_t dark_since_ms=-1, bright_since_ms=-1;
    int64_t last=-1, lease=0, until=0;
    Operation manual=Operation::None;
    unsigned faults=0;
    int64_t night_day=-1, hard_stop=0, last_seen_ms=-1;
    float last_ambient_value=0; // 僅比較同一次有效取樣，不跨重啟還原
    bool closed=false, ambient_failed=false;
    int good=0;
    int64_t suspect_since=-1;
    Health effective=Health::Missing;
    bool low_confirmed=false, high_confirmed=false;
    int64_t settings_version=0;
    void resetLight() {
        dark_since_ms=bright_since_ms=-1;
        low_confirmed=high_confirmed=false;
    }
};
enum Fault : unsigned { Ambient=1, Lamp=2, Time=4, Offline=8, Official=16, Schedule=32 };
// 交給板端保存的安全狀態。只接受已驗證、同場域的紀錄，不保存開燈指令。
struct GuardRecord {
    int64_t night_day, hard_stop, off_until;
    bool closed, locked, ambient_failed;
    bool operator==(const GuardRecord& other) const {
        return night_day==other.night_day && hard_stop==other.hard_stop &&
               off_until==other.off_until && closed==other.closed &&
               locked==other.locked && ambient_failed==other.ambient_failed;
    }
};
// 儲存端僅在確認為首次初始化時建立空白保護紀錄。讀取或寫入失敗均禁止開燈。
struct GuardStore {
    virtual ~GuardStore() = default;
    virtual bool loadGuard(GuardRecord& record) = 0;
    virtual bool saveGuard(const GuardRecord& record) = 0;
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
    bool command_accepted=false;
};
inline Decision step(State& s, const Input& i, const Policy& p) {
    if (i.settings_version!=s.settings_version) {
        s.resetLight();
        s.settings_version=i.settings_version;
    }
    bool field=i.field.usable(i.now), official=i.cwa.usable(i.now);
    const Window& normal=field ? i.field : i.cwa;
    auto health=i.frame.ambient.health;
    // A 提供電氣診斷，D 檢查時效與順序。時間窗按採樣毫秒而非輪詢次數累積。
    const bool gap = s.last>=0 && (i.mono<s.last || i.mono-s.last>p.gap);
    const auto stamp=i.frame.ambient.sampled_ms;
    const auto now_ms=i.sampleClock();
    const auto max_age=int64_t(p.gap)*1000;
    const bool fresh=stamp>s.last_seen_ms;
    const bool hole=fresh && s.last_seen_ms>=0 && stamp-s.last_seen_ms>max_age;
    if (health==Health::Valid || health==Health::Suspect) {
        if (!std::isfinite(i.frame.ambient.value) || stamp<0 || stamp>now_ms)
            health=Health::Invalid;
        else if (stamp<s.last_seen_ms || now_ms-stamp>max_age)
            health=Health::Stale;
        else if (!fresh && health==Health::Valid) {
            // 重複輪詢不能讓同一筆取樣變健康。新故障診斷仍有優先權。
            if (s.effective!=Health::Valid && s.effective!=Health::Recovering)
                health=s.effective;
            else if (i.frame.ambient.value!=s.last_ambient_value)
                health=Health::Suspect;
        }
    }
    if (health==Health::Suspect) {
        if (s.suspect_since<0) s.suspect_since=i.mono;
        if (i.mono-s.suspect_since >= (p.suspect_s>0 ? p.suspect_s : p.gap))
            health=Health::Invalid;
    } else s.suspect_since=-1;
    if (health!=Health::Valid || gap || hole || !i.clock) s.good=0;
    if (health!=Health::Valid && health!=Health::Suspect) s.ambient_failed=true;
    if (i.clock && s.ambient_failed && health==Health::Valid && fresh && p.recovery_samples>=2) {
        if (++s.good>=p.recovery_samples) {
            s.ambient_failed=false;
            s.good=0;
        }
    }
    // 正常期與失時期間讀過的樣本也不能在恢復時重算。
    if (fresh && stamp<=now_ms) {
        s.last_seen_ms=stamp;
        if (health==Health::Valid) s.last_ambient_value=i.frame.ambient.value;
    }
    bool failed=s.ambient_failed;
    s.effective=failed && health==Health::Valid ? Health::Recovering : health;
    bool suspect=health==Health::Suspect && !failed;
    const Window& window=failed ? i.cwa : normal;
    const bool missing=!window.usable(i.now);
    auto f=i.frame.feedback;
    if (i.feedback_due && f!=(s.on ? Feedback::On : Feedback::Off)) s.locked=true;
    unsigned old=s.faults;
    s.faults=(failed?Ambient:0u)|(s.locked?Lamp:0u)|(!i.clock?Time:0u)|
        (!i.online?Offline:0u)|(!official?Official:0u)|(missing?Schedule:0u);
    bool accepted=false;
    auto finish=[&](bool on,const char* strategy) {
        s.on=on;
        return Decision{on,strategy,field?"FIELD":official?"CWA":"NONE",
                        s.faults & ~old, old & ~s.faults,accepted};
    };
    if (gap || hole || failed || suspect) s.resetLight();
    s.last=i.mono;
    // 使用臺灣當地日落日期作夜晚鍵。保留本夜最早已知截止，即使來源失效。
    const auto day=[](int64_t t){ return (t+8*3600)/86400; };
    const int64_t key=day(normal.sunset);
    const bool paired=!(field && official) || key==day(i.cwa.sunset);
    const bool inconsistent=!paired || ((field || official) && key<s.night_day);
    if (inconsistent) s.faults|=Schedule;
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
    // 無排程時可能也沒有光照門檻。只允許保存 OFF，不能據此解除停控。
    const bool bad_threshold=!std::isfinite(p.low) || !std::isfinite(p.high) || p.low>=p.high;
    if (!i.clock || s.locked || i.off_unconfirmed || inconsistent || ((field || official) && bad_threshold) ||
        p.dark<=0 || p.bright<=0 || p.gap<=0 || p.max_lease<=0) {
        if (s.manual==Operation::On) s.manual=Operation::None;
        s.resetLight();
        return finish(false,"BLOCKED");
    }
    bool night=!missing && window.contains(i.now) && (key!=s.night_day || !s.closed);
    accepted=!missing && i.cmd.op==Operation::Auto && i.now<i.cmd.expires;
    if (s.manual!=Operation::None && (i.mono>=s.until || i.now>=s.lease || accepted)) {
        s.on=false; // 回到自動時不可沿用手動開燈的狀態
        s.manual=Operation::None;
    }
    // 手動 ON 只可覆寫明暗門檻。可疑時不新開或續租，確認失效後交回 S0。
    if ((!night || failed) && s.manual==Operation::On) s.manual=Operation::None;
    const bool allow_on=night && s.effective==Health::Valid && s.manual!=Operation::Off;
    if ((i.cmd.op==Operation::Off || (i.cmd.op==Operation::On && allow_on)) &&
        i.now<i.cmd.expires && i.now<i.cmd.lease && i.cmd.lease-i.now<=p.max_lease) {
        s.manual=i.cmd.op;
        accepted=true;
        s.lease=i.cmd.lease;
        s.until=i.mono+(s.lease-i.now);
    }
    if (missing) {
        s.resetLight();
        return finish(false,"BLOCKED");
    }
    if (s.manual!=Operation::None) {
        s.resetLight();
        return finish(s.manual==Operation::On,"MANUAL");
    }
    if (failed) return finish(night,"S0");
    if (suspect) return finish(night && s.on,"HOLD");
    if (fresh) {
        const float x=i.frame.ambient.value;
        auto sustained=[stamp](bool matches,int64_t& since,int seconds) {
            if (!matches) { since=-1; return false; }
            if (since<0) since=stamp;
            return stamp-since>=int64_t(seconds)*1000;
        };
        s.low_confirmed=sustained(x<p.low,s.dark_since_ms,p.dark);
        s.high_confirmed=sustained(x>p.high,s.bright_since_ms,p.bright);
    }
    return finish(night && (s.on ? !s.high_confirmed : s.low_confirmed),"NORMAL");
}
}
