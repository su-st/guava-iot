#include "src/board/runtime.hpp"
#include "src/board/wire.hpp"
#include "src/drivers/mock.hpp"
#include "fixture.hpp"
#include <cassert>
#include <cstdio>
#include <string>

using namespace guava;
using namespace guava::board;
using namespace board_test;
struct Bench {
    Mock hw;
    MemoryStore memory;
    Runtime<MemoryStore> app;
    unsigned lampFaults=0;
    explicit Bench(MemoryStore initial={}) : memory(initial),app(hw,memory,
        {schedule.updated,schedule.expires,300,2},{0,-1},policy,{4,2}) {}
    bool stepAt(int sec,Health health=Health::Valid,Feedback f=Feedback::Off,
                int64_t sync=0,const Snapshot* msg=nullptr) {
        auto& a=hw.injected;
        a.ambient={schedule.settings.minimum,health,sec*1000};
        a.lamp={0,Health::Valid,sec*1000};
        a.feedback=f;
        return app.cycle(sec*1000,sync,false,msg,[&](const Transition& t){
            if (!std::strcmp(t.type,"LAMP_FAULT")) ++lampFaults;
        });
    }
    void start(Health h=Health::Valid,const Snapshot* msg=&schedule) {
        assert(app.begin() && hw.calls==1 && !hw.requested);
        assert(stepAt(0,h,Feedback::Off,schedule.sent,msg));
    }
};

void control() {
    Bench cold;
    assert(!cold.stepAt(0) && !cold.hw.calls);
    assert(cold.app.begin() && cold.stepAt(0,Health::Invalid));
    assert(!cold.hw.requested && cold.app.version()==-1);
    Bench b;
    b.start();
    for (int t=1;t<policy.dark;++t) {
        assert(b.stepAt(t) && !b.hw.requested);
    }
    assert(b.stepAt(policy.dark) && b.hw.requested && b.hw.calls==2);
    assert(!std::strcmp(b.hw.last_reason,"NORMAL"));
    for (int t=policy.dark+1;t<=policy.dark+4;++t) assert(b.stepAt(t));
    assert(!b.hw.requested && b.app.blocked() && b.lampFaults==1);
    Bench reboot(b.memory);
    reboot.start(Health::Invalid,nullptr);
    assert(reboot.app.blocked() && !reboot.hw.requested);
    assert(reboot.app.version()==schedule.version);
    Bench fault;
    fault.start(Health::Invalid);
    assert(fault.hw.requested && !std::strcmp(fault.hw.last_reason,"S0"));
    for (int t=1;t<300;++t) {
        assert(fault.stepAt(t,Health::Invalid,Feedback::On));
        assert(fault.hw.requested);
    }
    assert(fault.stepAt(300,Health::Invalid,Feedback::On) && !fault.hw.requested);
    auto unofficial=schedule;
    for (auto& d:unofficial.days) d.cwa={};
    Bench noS0;
    noS0.start(Health::Invalid,&unofficial);
    assert(!noS0.hw.requested);
    Bench broken;
    broken.memory.healthy=false;
    broken.start(Health::Invalid);
    assert(!broken.hw.requested && broken.app.blocked());
    Bench refused;
    refused.hw.last_id=10;
    assert(!refused.app.begin() && refused.app.blocked());
    Bench rollback;
    rollback.start(Health::Invalid);
    assert(rollback.stepAt(1,Health::Invalid,Feedback::On));
    assert(!rollback.stepAt(0) && !rollback.hw.requested && rollback.app.blocked());
    if (schedule.settings.forecast.ready) {
        Planner p({0,-1});
        assert(p.reload(b.memory,schedule.sent));
        assert(p.select(schedule.sent).predictedReady(policy.dark)==schedule.settings.forecast.ready);
        std::puts("R5 predictedReady OK");
    }
    std::puts("OFF / clock / R3 / feedback lock / restart / S0 / TTL / storage / driver OK");
}

void packets() {
    Inbox inbox;
    inbox.reset(1);
    std::string payload(4096,'x');
    int delivered=0;
    auto receive=[&](Kind k,const char* p,int size,int retained){
        assert(std::string(p,size)==payload.substr(0,size));
        assert(k==Kind::Schedule ? retained==1 : retained==0);
        ++delivered;
    };
    auto topic=route(Kind::Schedule).topic;
    Fragment f{1,7,1,1,topic,int(std::strlen(topic)),0,4096,payload.data(),1024};
    auto next=f;
    next.topic=nullptr; next.topicSize=0; next.offset=1024; next.size=3072;
    assert(inbox.accept(f,receive)==Result::Partial);
    assert(inbox.accept(next,receive)==Result::Complete && delivered==1);
    assert(inbox.accept(f,receive)==Result::Partial);
    inbox.reset(2);
    assert(inbox.accept(next,receive)==Result::Reject);
    f.connection=next.connection=2;
    assert(inbox.accept(f,receive)==Result::Partial);
    ++next.offset;
    assert(inbox.accept(next,receive)==Result::Reject);
    f.total=4097;
    assert(inbox.accept(f,receive)==Result::Reject);
    f.topic=route(Kind::Command).topic;
    f.topicSize=int(std::strlen(f.topic)); f.total=1024;
    for (int flag:{-1,1,2}) {
        f.retain=flag;
        assert(inbox.accept(f,receive)==Result::Reject);
    }
    f.retain=0; f.qos=0;
    assert(inbox.accept(f,receive)==Result::Reject);
    f.qos=1;
    assert(inbox.accept(f,receive)==Result::Complete && delivered==2);
    Link link;
    link.connected(2);
    assert(!link.canSync() && !link.ready());
    link.wifiChanged(true);
    assert(link.canSync());
    link.connected(2);
    link.suback(2,Kind::Schedule,1);
    assert(link.receive(f,receive)==Result::Reject);
    link.suback(2,Kind::Command,1);
    assert(link.ready() && link.receive(f,receive)==Result::Complete);
    link.wifiChanged(false);
    assert(!link.ready() && link.receive(f,receive)==Result::Reject);
    link.wifiChanged(true);
    link.connected(3);
    link.suback(2,Kind::Command,1);
    link.suback(3,Kind::Schedule,1);
    assert(!link.ready());
    link.suback(3,Kind::Command,0);
    assert(!link.ready() && delivered==3);
    f.total=1025;
    assert(inbox.accept(f,receive)==Result::Reject);
    f.topic="guava/esp01/command"; f.topicSize=int(std::strlen(f.topic)); f.total=1024;
    assert(inbox.accept(f,receive)==Result::Reject && delivered==3);
    assert(route(Kind::Status).retain && route(Kind::Status).qos==1);
    assert(!route(Kind::Event).retain && route(Kind::Event).qos==1);
    assert(!route(Kind::Ack).retain && route(Kind::Ack).qos==1);
    assert(!route(Kind::Telemetry).retain && !route(Kind::Telemetry).qos);
    std::puts("MQTT simulation route / retain / qos / limits / fragments / reconnect OK");
}

int main() {
    control();
    packets();
}
