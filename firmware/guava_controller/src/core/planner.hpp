#pragma once
#include "monitor.hpp"
#include <algorithm>

namespace guava {
inline int64_t taipeiStart(int64_t utc) {
    return (utc+28800)/86400*86400-28800;
}

struct ClockPolicy { int64_t earliest, latest; int ttl, max_jump; };
class LocalClock {
    ClockPolicy limits_;
    int64_t base_=0, origin_=0, last_=-1, seen_=0;
public:
    explicit LocalClock(ClockPolicy limits): limits_(limits) {}
    // sync 為已驗證的校時事件，0 表示本輪沒有新同步。回傳 0 對應 timestamp=null。
    int64_t read(int64_t mono, int64_t sync=0) {
        const auto& p=limits_;
        bool bad=mono<0 || mono<last_ || p.earliest<=0 || p.latest<=p.earliest ||
                 p.ttl<=0 || p.max_jump<0;
        last_=mono;
        if (bad || (sync && (sync<p.earliest || sync>=p.latest))) {
            base_=seen_=0;
            return 0;
        }
        const auto elapsed=mono-origin_;
        // 過期只停止輸出，保留上次可信錨點供下次同步檢查跳時。
        if (sync) {
            // 整秒取樣與晶振漂移會讓正常校時早一兩秒。容許範圍內接受新錨點，輸出停在已回報的時間。
            if (seen_-sync>p.max_jump || (base_ && std::abs((sync-base_)-elapsed)>p.max_jump)) {
                base_=seen_=0;
                return 0; // 本輪必須關閉，另一次可信同步才能恢復
            }
            origin_=mono;
            base_=sync;
        } else if (!base_ || elapsed>=p.ttl || elapsed>=p.latest-base_) {
            return 0;
        }
        return seen_=std::max(seen_,base_+(mono-origin_));
    }
};

// 只接收已通過 v1.1 路由、身分、日期、來源及結構驗證的資料。
// 所有日期鍵為臺北零點的 UTC 秒，缺值在此內部介面以 0 表示。
struct Solar { int64_t rise=0, set=0; };
struct SolarDay { int64_t start=0; Solar field, cwa; };
enum class NormalSource { None, Field, Cwa };
struct Forecast {
    int64_t target=0, frozen=0, dark=0, ready=0, s1=0;
    double offset_min=0;
    NormalSource source=NormalSource::None;
};
// R5：以偏差秒而非大數值 epoch 處理二進位浮點尾差，保留原始分鐘。
inline bool matchesDark(int64_t dark,int64_t sunset,double minutes) {
    const double seconds=minutes*60.0;
    if (dark<=0 || sunset<=0 || !std::isfinite(seconds)) return false;
    const double nearest=std::round(seconds);
    const double rounded=std::abs(seconds-nearest)<=1e-9 ? nearest : std::ceil(seconds);
    return double(dark-sunset)==rounded;
}
struct Settings {
    float minimum=0, low=0, high=0, maximum=0;
    bool inverted=false;
    Forecast forecast;
    // 模擬介面以十六進位攜帶最多 128 bytes 的 JSON 設定識別，隨門檻一起凍結。
    char config_hex[257]{};
};
struct Snapshot {
    int64_t version=0, updated=0, sent=0, expires=0;
    SolarDay days[3]{};
    Settings settings;
};
struct CacheImage {
    Snapshot latest;
    int64_t frozen_day=0, frozen_until=0, frozen_version=0;
    Settings frozen;
};
struct NightPolicy {
    int margin; // 日出前秒數
    int cutoff; // 距日落日零點秒數，-1 明確停用固定截止
};
struct Plan {
    Window field, cwa;
    Settings settings;
    int64_t version=-1, settings_version=-1, night=0;
    bool usable() const { return field.valid || cwa.valid; }
    int64_t stop() const {
        if (!field.valid) return cwa.cutoff;
        return cwa.valid ? std::min(field.cutoff,cwa.cutoff) : field.cutoff;
    }
    // R5 正常預測僅供比較，與官方 S1 分開驗算。
    int64_t predictedReady(int dark_s) const {
        const auto& f=settings.forecast;
        if (!cwa.valid || f.target!=night || !f.frozen || f.frozen>cwa.sunset ||
            dark_s<=0 || !matchesDark(f.dark,cwa.sunset,f.offset_min) ||
            f.source!=(field.valid ? NormalSource::Field : NormalSource::Cwa)) return 0;
        const auto expected=std::max(field.valid?field.sunset:cwa.sunset,f.dark+dark_s);
        return expected==f.ready && expected<stop() ? expected : 0;
    }
};

class Planner {
    CacheImage cache_{};
    NightPolicy rule_;
    bool loaded_=false;
    int64_t disk_version_=-1;
    static bool validSolar(const Solar& s,int64_t day) {
        return (!s.rise && !s.set) ||
               (day<=s.rise && s.rise<s.set && s.set<day+86400);
    }
    static bool valid(const Snapshot& s,int64_t now) {
        if (!now || s.version<0 || s.updated<=0 || s.updated>s.sent ||
            s.sent>now || now>=s.expires || taipeiStart(s.updated)!=s.days[1].start ||
            now<s.days[0].start || now>=s.days[2].start+86400) return false;
        const auto& t=s.settings;
        if (!(0<=t.minimum && t.minimum<=t.low && t.low<t.high &&
              t.high<=t.maximum && std::isfinite(t.maximum))) return false;
        auto start=s.days[1].start-86400;
        for (const auto& d:s.days) {
            if (d.start!=start || !validSolar(d.field,start) || !validSolar(d.cwa,start))
                return false;
            start+=86400;
        }
        return true;
    }
    Window pair(Solar a,Solar b,int64_t day) const {
        if (!a.set || !b.rise || rule_.margin<0 || rule_.cutoff< -1 ||
            rule_.cutoff>=172800) return {};
        auto stop=b.rise-rule_.margin;
        if (rule_.cutoff>=0) stop=std::min(stop,day+rule_.cutoff);
        if (stop<=a.set) return {};
        return {a.set,stop,cache_.latest.expires,true};
    }
public:
    explicit Planner(NightPolicy rule):rule_(rule) {}
    int64_t version() const { return loaded_ ? cache_.latest.version : -1; }
    Plan select(int64_t now) const {
        const auto& s=cache_.latest;
        if (!loaded_ || !valid(s,now)) return {};
        const auto today=taipeiStart(now);
        for (int j=0;j<2;++j) {
            const auto& a=s.days[j];
            const auto& b=s.days[j+1];
            if (a.start!=today && b.start!=today) continue;
            Plan p{pair(a.field,b.field,a.start),pair(a.cwa,b.cwa,a.start),
                   s.settings,s.version,s.version,a.start};
            // 凌晨先找昨夜，日出後才使用今天傍晚的整對資料。
            if (b.start==today && now>=std::max(b.field.rise,b.cwa.rise)) continue;
            if (cache_.frozen_day==a.start) {
                if (now>=cache_.frozen_until) return {};
                p.settings=cache_.frozen;
                p.settings_version=cache_.frozen_version;
            }
            return p;
        }
        return {};
    }
    // 儲存介面負責場域隔離、完整性及原子切換。讀回仍須可信時間。
    template<class Store>
    bool reload(Store& store,int64_t now) {
        CacheImage saved{};
        if (!store.read(saved) || saved.latest.version<disk_version_) return false;
        disk_version_=saved.latest.version; // 已過期仍保留防倒版下限
        if (!valid(saved.latest,now) || saved.latest.version<=version()) return false;
        cache_=saved;
        loaded_=true;
        return true;
    }
    template<class Store>
    bool install(const Snapshot& next,int64_t now,Store& store) {
        // 冷啟動即使先收到保留訊息，也不可把舊版本蓋回磁碟。
        if (!loaded_ && now) reload(store,now);
        if (!valid(next,now) || next.version<=std::max(version(),disk_version_) ||
            next.updated<cache_.latest.updated || next.sent<cache_.latest.sent) return false;
        CacheImage staged{};
        staged.latest=next;
        auto old=select(now);
        if (cache_.frozen_day && now<cache_.frozen_until &&
            now<cache_.frozen_day+86400*2 && old.night==cache_.frozen_day) {
            staged.frozen_day=cache_.frozen_day;
            staged.frozen=cache_.frozen;
            staged.frozen_version=cache_.frozen_version;
            staged.frozen_until=cache_.frozen_until;
        } else if (old.usable() && (old.field.contains(now) || old.cwa.contains(now))) {
            staged.frozen_day=old.night;
            staged.frozen=old.settings;
            staged.frozen_version=old.settings_version;
            staged.frozen_until=cache_.latest.expires;
        }
        if (!store.replaceVerified(staged)) return false;
        cache_=staged;
        loaded_=true;
        disk_version_=next.version;
        return true;
    }
};

// 呼叫端每輪提供原始 ADC，禁止對同一樣本重複反轉。
template<class Emit>
inline Decision runPlan(Monitor& monitor, Input& i, int64_t now,const Plan& plan,
                        Policy policy,FeedbackPolicy feedback,Emit emit) {
    i.clock=now!=0;
    i.now=now;
    i.settings_version=plan.settings_version;
    i.field=i.clock ? plan.field : Window{};
    i.cwa=i.clock ? plan.cwa : Window{};
    if (plan.usable()) {
        const auto& t=plan.settings;
        policy.low=t.low;
        policy.high=t.high;
        auto& a=i.frame.ambient;
        if (a.health==Health::Valid) {
            // 有限值超出模型適用範圍不等於已確認斷線，接續核心的可疑觀察窗。
            if (!std::isfinite(a.value)) a.health=Health::Invalid;
            else if (a.value<t.minimum || a.value>t.maximum) a.health=Health::Suspect;
            else if (t.inverted) a.value=t.maximum-a.value+t.minimum;
        }
    }
    return monitor.update(i,policy,feedback,emit);
}
}
