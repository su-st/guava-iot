#pragma once
#include <iostream>
#include <vector>
#include "monitor.hpp"
#include "mock.hpp"

// 只接受合成樣本。輸出每輪判斷及異常轉換，交由 Python 組裝驗證封包。
inline int runMonitor() {
    using namespace guava;
    Policy p{};
    FeedbackPolicy limits{};
    Input i{};
    if (!(std::cin>>p.low>>p.high>>p.dark>>p.bright>>p.gap>>p.max_lease
          >>p.recovery_samples>>p.suspect_s>>limits.timeout_s>>limits.max_age_s
          >>i.field.sunset>>i.field.cutoff>>i.field.expires
          >>i.cwa.sunset>>i.cwa.cutoff>>i.cwa.expires)) return 2;
    Mock hw;
    Monitor monitor;
    int h,f;
    uint64_t id=0;
    if (!hw.requestLamp(false,++id)) return 3;
    while (std::cin>>i.now>>i.mono>>i.clock>>i.online>>i.field.valid>>i.cwa.valid
           >>hw.injected.ambient.value>>h>>hw.injected.ambient.sampled_ms
           >>f>>hw.injected.lamp.sampled_ms) {
        hw.injected.ambient.health=static_cast<Health>(h);
        hw.injected.lamp.health=Health::Valid;
        hw.injected.feedback=static_cast<Feedback>(f);
        i.frame=hw.poll(i.mono*1000);
        i.frame.feedback=hw.tick(i.mono*1000);
        std::vector<Transition> events;
        const auto d=monitor.update(i,p,limits,[&](Transition e){events.push_back(e);});
        if (d.on!=hw.requested && !hw.requestLamp(d.on,++id)) return 3;
        hw.render({i.frame,i.clock,d.on,d.strategy});
        const auto& s=monitor.state();
        std::cout<<hw.requested<<' '<<hw.calls<<' '<<d.strategy<<' '<<d.normal_source
                 <<' '<<static_cast<int>(s.effective)<<' '<<static_cast<int>(i.frame.feedback)
                 <<' '<<s.faults;
        for (const auto& e:events)
            std::cout<<'|'<<e.incident.serial<<' '<<e.incident.started<<' '<<e.type<<' '
                     <<e.phase<<' '<<e.severity<<' '<<e.reason<<' '<<e.revision;
        std::cout<<'\n';
    }
    return std::cin.eof()?0:1;
}
