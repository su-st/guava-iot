#include "src/board/bench.hpp"
#include "src/board/guard_image.hpp"
#include "fixture.hpp"
#include <fstream>
#include <iostream>
#include <cassert>
using namespace guava;
using namespace guava::board;
struct Fake final:SensorSource {
    int64_t ms=0;
    int64_t nowMs() override { return ms; }
    Sample readAdc(AdcChannel) override { return {2000,Health::Valid,ms}; }
    DhtSamples readDht() override { return {}; }
};
struct Disk {
    Image data{};
    bool writeImage(const Image& i){data=i;return true;}
    bool readImage(Image& i){i=data;return true;}
};
std::string read(const char* k) {
    std::ifstream f(std::string("contracts/v1/examples/measured/")+k+".json");
    assert(f);
    return {std::istreambuf_iterator<char>(f),{}};
}
int main() {
    static_assert(measured);
    assert(benchBroker("mqtt://192.168.1.2:1884"));
    for (auto s:{"mqtt://127.0.0.1:1884","mqtt://192.168.1.1:1883","mqtt://10.1.1.1:1884/x",
                 "mqtt://172.32.1.1:1884","mqtt://192.168.1.300:1884","mqtt://010.0.0.1:1884"})
        assert(!benchBroker(s));
    Fake src;
    struct OffOnly final:LampOutput {
        bool beginOff() override {return true;}
        bool write(bool) override {return false;}
    } noPin;
    struct Screen final:DisplayOutput {
        int count=0;
        void show(const OledFrame&) override { ++count; }
    } screen;
    LampDriver lamp(noPin,[]()->int64_t{return 0;});
    assert(lamp.begin(true));
    HardwareAdapter acq(src,{4095,LightDirection::BrighterLower,3000,6000},{1000,2500},lamp,screen);
    BenchHardware hw(acq,true); // 已接輸出但無光學確認，仍必須永久鎖定
    assert(!hw.requestLamp(true,1) && hw.tick(0)==Feedback::Unknown);
    Disk disk;
    GuardSlot<Disk> guard(disk,11);
    assert(Monitor(guard).state().locked);
    assert(guard.saveGuard(checkpoint(State{})));
    MemoryStore cache;
    auto now=board_test::schedule.sent;
    Runtime<MemoryStore> app(hw,cache,{now-100,now+86400,300,2},{0,-1},board_test::policy,{4,2},guard);
    Identity id{"test-device","test-host",60,900,"test-c1"};
    Session<MemoryStore> engine(app,id);
    assert(app.begin());
    auto schedule=read("schedule"),command=read("command");
    Snapshot snapshot{};
    Order order;
    auto valid=[&](Kind k,std::string body,int retained=0) {
        return decode(k,body.data(),body.size(),retained,id,now,snapshot,order);
    };
    assert(valid(Kind::Command,command) && valid(Kind::Schedule,schedule,1));
    assert(!valid(Kind::Command,command,1) && !valid(Kind::Command,command,-1));
    for (auto s:{"simulation","replay"}) {
        auto bad=command;
        bad.replace(bad.find("measured"),8,s);
        assert(!valid(Kind::Command,bad));
    }
    auto bad=schedule;
    bad.replace(bad.find("FIELD+CWA"),9,"SIMULATION");
    assert(!valid(Kind::Schedule,bad));
    id.approvedConfig="not-approved";
    assert(!valid(Kind::Schedule,schedule));
    auto send=[](Kind k,const std::string& body){
        std::cout<<route(k).topic<<" "<<body<<"\n";
        return true;
    };
    send(Kind::Status,engine.will());
    Incoming plan{Kind::Schedule,schedule.data(),int(schedule.size()),1};
    Incoming cmd{Kind::Command,command.data(),int(command.size()),0};
    for(int i=0;i<8;i++) {
        src.ms=i*1000+33;
        assert(acq.refresh());
        assert(engine.tick(src.ms,i?0:now,true,i==0?&plan:i<3?&cmd:nullptr,send));
        assert(!app.requested());
    }
    assert(screen.count==8 && app.frame().ambient.value==2000);
    assert(app.version()==board_test::schedule.version && app.blocked());
    assert(Monitor(guard).state().locked);
    disk.data[2]^=1;
    GuardRecord rec{};
    assert(!guard.loadGuard(rec));
}
