#pragma once
#include "shadow.hpp"
#include "mock.hpp"
#include <filesystem>
#include <fstream>
#include <cstring>
#include <iostream>
#include <type_traits>
#include <vector>

namespace simulation {
using namespace guava;
// 僅供同一測試執行檔與隔離目錄。檢查意外損壞，不用於跨版本或不可信輸入。
class MockDisk {
    std::filesystem::path file_;
    static uint32_t checksum(const CacheImage& image) {
        static_assert(std::is_trivially_copyable<CacheImage>::value);
        const auto bytes=reinterpret_cast<const unsigned char*>(&image);
        uint32_t result=2166136261u;
        for (size_t n=0;n<sizeof image;++n) result=(result^bytes[n])*16777619u;
        return result;
    }
    static bool load(const std::filesystem::path& path, CacheImage& image) {
        std::ifstream in(path,std::ios::binary);
        uint32_t sum=0;
        return in.read(reinterpret_cast<char*>(&sum),sizeof sum) &&
               in.read(reinterpret_cast<char*>(&image),sizeof image) &&
               in.peek()==EOF && checksum(image)==sum;
    }
public:
    bool damage=false;
    explicit MockDisk(const std::string& folder):
        file_(std::filesystem::path(".venv")/folder/"schedule.bin") {}
    bool read(CacheImage& out) const { return load(file_,out); }
    bool replaceVerified(const CacheImage& image) const {
        auto staging=file_;
        staging+=".tmp";
        auto sum=checksum(image);
        if (damage) ++sum;
        std::ofstream out(staging,std::ios::binary);
        out.write(reinterpret_cast<const char*>(&sum),sizeof sum);
        out.write(reinterpret_cast<const char*>(&image),sizeof image);
        out.close();
        CacheImage check{};
        if (!out || !load(staging,check) || std::memcmp(&check,&image,sizeof image)) return false;
        std::error_code error;
        std::filesystem::rename(staging,file_,error);
        return !error;
    }
};

inline bool parse(Snapshot& s) {
    std::cin>>s.version>>s.updated>>s.sent>>s.expires;
    for (auto& d:s.days)
        std::cin>>d.start>>d.field.rise>>d.field.set>>d.cwa.rise>>d.cwa.set;
    auto& t=s.settings;
    auto& f=t.forecast;
    return bool(std::cin>>t.minimum>>t.low>>t.high>>t.maximum>>t.inverted
                >>f.target>>f.frozen>>f.dark>>f.ready>>f.s1>>f.offset_min>>f.field);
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
    Monitor monitor;
    Shadows shadows;
    Mock hw;
    uint64_t id=0;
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
            disk.damage=action==2;
            accepted=planner.install(s,now,disk);
        } else if (action==3) accepted=planner.reload(disk,now);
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
        auto pair=shadows.evaluate(i,plan,policy,b,injected,before,stop);
        std::cout<<now<<' '<<accepted<<' '<<planner.version()<<' '<<plan.settings_version
                 <<' '<<plan.night<<' '<<plan.stop()<<' '<<plan.settings.low
                 <<' '<<hw.requested<<' '<<hw.calls<<' '<<d.strategy<<' '<<d.normal_source
                 <<' '<<state.faults<<' '<<plan.predictedReady(policy.dark);
        for (auto c:{pair.s1,pair.s2})
            std::cout<<' '<<c.available<<' '<<c.decision<<' '<<c.at<<' '<<c.reason;
        if (mqtt) {
            std::cout<<' '<<d.command_accepted<<' '<<(state.manual!=Operation::None)
                     <<' '<<static_cast<int>(state.effective)<<' '<<static_cast<int>(i.frame.feedback);
            std::cout<<':';
            monitor.visitActive([](uint64_t serial){std::cout<<' '<<serial;});
            for (const auto& e:events)
                std::cout<<'|'<<e.incident.serial<<' '<<e.incident.started<<' '<<e.type<<' '
                         <<e.phase<<' '<<e.severity<<' '<<e.reason<<' '<<e.revision;
        }
        std::cout<<std::endl;
    }
    return std::cin.eof()?0:2;
}
