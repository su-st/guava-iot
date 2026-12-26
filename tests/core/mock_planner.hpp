#pragma once
#include "shadow.hpp"
#include "mock.hpp"
#include <filesystem>
#include <fstream>
#include <cstring>
#include <iostream>
#include <type_traits>
#include <vector>
#include <array>

namespace simulation {
using namespace guava;
// 僅供同一測試執行檔與隔離目錄。檢查意外損壞，不用於跨版本或不可信輸入。
class MockDisk final : public GuardStore {
    std::filesystem::path file_;
    std::filesystem::path guard_;
    // 每個隔離資料夾代表獨立模擬裝置。版本、裝置及欄位皆納入完整性檢查。
    using SavedGuard=std::array<int64_t,8>;
    int64_t device_;
    template<class T>
    static uint32_t checksum(const T& image) {
        static_assert(std::is_trivially_copyable<T>::value);
        const auto bytes=reinterpret_cast<const unsigned char*>(&image);
        uint32_t result=2166136261u;
        for (size_t n=0;n<sizeof image;++n) result=(result^bytes[n])*16777619u;
        return result;
    }
    template<class T>
    static bool load(const std::filesystem::path& path, T& image) {
        std::ifstream in(path,std::ios::binary);
        uint32_t sum=0;
        return in.read(reinterpret_cast<char*>(&sum),sizeof sum) &&
               in.read(reinterpret_cast<char*>(&image),sizeof image) &&
               in.peek()==EOF && checksum(image)==sum;
    }
    template<class T>
    static bool replace(const std::filesystem::path& path,const T& image,bool corrupt=false) {
        auto staging=path;
        staging+=".tmp";
        auto sum=checksum(image);
        if (corrupt) ++sum;
        std::ofstream out(staging,std::ios::binary);
        out.write(reinterpret_cast<const char*>(&sum),sizeof sum);
        out.write(reinterpret_cast<const char*>(&image),sizeof image);
        out.close();
        T check{};
        if (!out || !load(staging,check) || std::memcmp(&check,&image,sizeof image)) return false;
        std::error_code error;
        std::filesystem::rename(staging,path,error);
        return !error;
    }
public:
    bool damage=false;
    explicit MockDisk(const std::string& folder):
        file_(std::filesystem::path(".venv")/folder/"schedule.bin"),
        guard_(file_.parent_path()/"guard.bin") {
        uint32_t tag=2166136261u;
        for (unsigned char c:folder) tag=(tag^c)*16777619u;
        device_=tag;
    }
    bool read(CacheImage& out) const { return load(file_,out); }
    bool replaceVerified(const CacheImage& image) const { return replace(file_,image,damage); }
    bool saveGuard(const GuardRecord& r) override {
        return replace(guard_,SavedGuard{1,device_,r.night_day,r.hard_stop,r.off_until,
                                        r.closed,r.locked,r.ambient_failed});
    }
    bool loadGuard(GuardRecord& out) override {
        std::error_code ec;
        if (std::filesystem::is_empty(guard_.parent_path(),ec) && !ec)
            return saveGuard(out);
        // 中斷的保護寫入可能比正式檔更新，不得退回舊紀錄。
        auto staging=guard_;
        staging+=".tmp";
        if (std::filesystem::exists(staging,ec) || ec) return false;
        SavedGuard v{};
        if (!load(guard_,v) || v[0]!=1 || v[1]!=device_ || v[2]<-1 || v[3]<0 || v[4]<0 ||
            ((v[2]==-1)!=(v[3]==0)) || (v[2]==-1 && v[5])) return false;
        for (size_t n=5;n<v.size();++n) if (v[n]!=0 && v[n]!=1) return false;
        out={v[2],v[3],v[4],v[5]!=0,v[6]!=0,v[7]!=0};
        return true;
    }
};

inline bool parse(Snapshot& s) {
    std::cin>>s.version>>s.updated>>s.sent>>s.expires;
    for (auto& d:s.days)
        std::cin>>d.start>>d.field.rise>>d.field.set>>d.cwa.rise>>d.cwa.set;
    auto& t=s.settings;
    auto& f=t.forecast;
    int source;
    if (!(std::cin>>t.minimum>>t.low>>t.high>>t.maximum>>t.inverted
                >>f.target>>f.frozen>>f.dark>>f.ready>>f.s1>>f.offset_min>>source) ||
        source<0 || source>2) return false;
    f.source=static_cast<NormalSource>(source);
    return true;
}
}

inline int runPlanner(const std::string& folder,bool mqtt=false) {
    using namespace simulation;
    if (folder.rfind("solar_",0)!=0 ||
        folder.find_first_not_of("abcdefghijklmnopqrstuvwxyz0123456789_")!=std::string::npos) return 2;
    MockDisk disk(folder);
    Policy policy{};
    ClockPolicy limits{};
    NightPolicy night{};
    if (!(std::cin>>limits.earliest>>limits.latest>>limits.ttl>>limits.max_jump
          >>night.margin>>night.cutoff>>policy.dark>>policy.bright>>policy.gap
          >>policy.max_lease>>policy.recovery_samples)) return 2;
    LocalClock clock(limits);
    Planner planner(night);
    Shadows shadows;
    Mock hw;
    uint64_t id=0;
    if (!hw.requestLamp(false,++id)) return 3;
    Monitor monitor(disk);
    bool checked_cache=false;
    Input i{};
    int64_t sync;
    int action;
    bool failed,injected,lit;
    Reference b;
    while (std::cin>>i.mono>>sync>>i.online) {
        const auto now=clock.read(i.mono,sync);
        if (mqtt) {
            // 先交回核心時鐘，讓接收端用同一時刻檢查指令及排程。
            std::cout<<now<<std::endl;
            int op;
            if (!(std::cin>>op>>i.cmd.expires>>i.cmd.lease) || op<0 || op>3) return 2;
            i.cmd.op=static_cast<Operation>(op);
        }
        if (!(std::cin>>action>>failed>>injected>>lit>>hw.injected.ambient.value
              >>b.mapped.value>>b.verified>>b.synchronous>>b.clean)) return 2;
        bool accepted=false;
        if (action==1 || action==2) {
            Snapshot s{};
            if (!parse(s)) return 2;
            if (mqtt) {
                std::string token;
                if (!(std::cin>>token) || token.size()>=sizeof s.settings.config_hex ||
                    token.size()%2 || token.find_first_not_of("0123456789abcdef")!=std::string::npos)
                    return 2;
                std::copy(token.begin(),token.end(),s.settings.config_hex);
            }
            disk.damage=action==2;
            accepted=planner.install(s,now,disk);
        } else if (action==3 || (!checked_cache && now)) {
            accepted=planner.reload(disk,now);
        }
        if (now) checked_cache=true;
        const auto plan=planner.select(now);
        hw.injected.ambient.health=failed?Health::Invalid:Health::Valid;
        hw.injected.ambient.sampled_ms=i.mono*1000;
        hw.injected.lamp={b.mapped.value,Health::Valid,i.mono*1000};
        hw.injected.feedback=lit?Feedback::On:Feedback::Off;
        i.frame=hw.poll(i.mono*1000);
        b.mapped.health=Health::Valid;
        b.mapped.sampled_ms=i.mono*1000;
        const bool before=hw.requested;
        std::vector<Transition> events;
        const auto d=runPlan(monitor,i,now,plan,policy,{4,2},[&](Transition e){
            if (mqtt) events.push_back(e);
        });
        if (d.on!=before && !hw.requestLamp(d.on,++id)) return 3;
        const auto& state=monitor.state();
        auto stop=state.night_day==(plan.night+28800)/86400 ? state.hard_stop : 0;
        auto pair=shadows.evaluate(i,plan,policy,b,mqtt ? state.ambient_failed : injected,before,stop);
        std::cout<<now<<' '<<accepted<<' '<<planner.version()<<' '<<plan.settings_version
                 <<' '<<plan.night<<' '<<plan.stop()<<' '<<plan.settings.low
                 <<' '<<hw.requested<<' '<<hw.calls<<' '<<d.strategy<<' '<<d.normal_source
                 <<' '<<state.faults<<' '<<plan.predictedReady(policy.dark);
        for (auto c:{pair.s1,pair.s2})
            std::cout<<' '<<c.available<<' '<<c.decision<<' '<<c.at<<' '<<c.reason;
        if (mqtt) {
            std::cout<<' '<<d.command_accepted<<' '<<(state.manual!=Operation::None)
                     <<' '<<static_cast<int>(state.effective)<<' '<<static_cast<int>(i.frame.feedback);
            std::cout<<':'<<plan.settings.config_hex<<':';
            monitor.visitActive([](uint64_t serial){std::cout<<' '<<serial;});
            for (const auto& e:events)
                std::cout<<'|'<<e.incident.serial<<' '<<e.incident.started<<' '<<e.type<<' '
                         <<e.phase<<' '<<e.severity<<' '<<e.reason<<' '<<e.revision;
        }
        std::cout<<std::endl;
    }
    return std::cin.eof()?0:2;
}
