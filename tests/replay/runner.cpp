#include <iostream>
#include "control.hpp"
#include "mock.hpp"
#include "../core/mock_monitor.hpp"
#include "../core/mock_planner.hpp"
#include <string>
using namespace guava;
int main(int argc,char** argv) {
    if (argc==3 && std::string(argv[1])=="--mqtt") return runPlanner(argv[2],true);
    if (argc==3 && std::string(argv[1])=="--planner") return runPlanner(argv[2]);
    if (argc==2 && std::string(argv[1])=="--monitor") return runMonitor();
    if (argc!=1) return 2;
    Policy p{};
    if (!(std::cin>>p.low>>p.high>>p.dark>>p.bright>>p.gap>>p.max_lease>>p.recovery_samples)) return 2;
    State s{};
    Mock hw;
    Input i;
    int reset,h,f,op;
    uint64_t id=0;
    while (std::cin>>reset>>i.now>>i.mono>>i.clock>>i.online
            >>i.field.sunset>>i.field.cutoff>>i.field.expires>>i.field.valid
            >>i.cwa.sunset>>i.cwa.cutoff>>i.cwa.expires>>i.cwa.valid
            >>hw.injected.ambient.value>>h>>hw.injected.ambient.sampled_ms>>f>>i.feedback_due>>op>>i.cmd.expires>>i.cmd.lease) {
        if(reset) { s=reset==2 ? restore(checkpoint(s)) : State{}; hw.requestLamp(false,++id); }
        hw.injected.ambient.health=static_cast<Health>(h);
        hw.injected.feedback=static_cast<Feedback>(f);
        i.cmd.op=static_cast<Operation>(op);
        i.frame=hw.poll(i.mono*1000);
        auto d=step(s,i,p);
        if (d.on!=hw.requested && !hw.requestLamp(d.on,++id)) return 3;
        hw.render({i.frame,i.clock,d.on,d.strategy});
        std::cout<<hw.requested<<' '<<hw.last_reason<<' '<<d.normal_source<<' '
                 <<d.opened<<' '<<d.cleared<<' '<<static_cast<int>(hw.tick(i.mono*1000))<<'\n';
    }
    return std::cin.eof()?0:1;
}
