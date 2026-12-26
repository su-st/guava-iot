// Q3/Q4：station_read／station_rgb 組裝（A HardwareAdapter + D BenchHardware）在已初始化 NVS 下的行為。
// 1) 無命令、無排程，只開機 6 秒：回饋恆 Unknown → 是否把鎖寫入保護紀錄。
// 2) 有效排程＋夜間＋實測 ON 命令：輸出腳是否曾被寫 ON。
#include "src/board/bench.hpp"
#include "src/board/guard_image.hpp"
#include "fixture.hpp"
#include <cassert>
#include <fstream>
#include <iostream>
using namespace guava; using namespace guava::board;
struct Fake final:SensorSource {
    int64_t ms=0; int adc=200;
    int64_t nowMs() override { return ms; }
    Sample readAdc(AdcChannel) override { return {float(adc),Health::Valid,ms}; }
    DhtSamples readDht() override { return {{25,Health::Valid,ms},{70,Health::Valid,ms}}; }
};
struct Disk { Image data{}; bool readImage(Image& i){i=data;return true;} bool writeImage(const Image& i){data=i;return true;} };
struct Pin final:LampOutput { bool attached; int onWrites=0,offWrites=0;
    explicit Pin(bool a):attached(a){}
    bool beginOff() override { return attached; }
    bool write(bool on) override { if(!attached) return false; (on?onWrites:offWrites)++; return true; } };
struct Screen final:DisplayOutput { int frames=0; void show(const OledFrame&) override { ++frames; } };
std::string read(const char* k){ std::ifstream f(std::string("contracts/v1/examples/measured/")+k+".json"); return {std::istreambuf_iterator<char>(f),{}}; }
int64_t clockMs=0; int64_t mono(){ return clockMs; }

int run(bool rgb,bool withCommand,int mode=0) {
    Fake src; Pin pin(rgb); Screen screen;
    LampDriver lamp(pin,mono);
    if (rgb) assert(lamp.begin(true));
    HardwareAdapter acq(src,{4095,LightDirection::BrighterLower,3000,6000},{1000,2500},lamp,screen);
    BenchHardware hw(acq,rgb);
    Disk disk; GuardSlot<Disk> guard(disk,77);
    assert(guard.saveGuard(checkpoint(State{})));          // 已授權初始化（模擬）
    if(mode==1) disk.data={};
    if(mode==2) disk.data[6]^=1;
    if(mode==3) { GuardSlot<Disk> other(disk,78); assert(other.saveGuard(checkpoint(State{}))); }
    if(mode==4) { State locked{}; locked.locked=true; assert(guard.saveGuard(checkpoint(locked))); }
    const auto original=disk.data;
    MemoryStore cache; auto now=board_test::schedule.sent;
    Runtime<MemoryStore> app(hw,cache,{now-100,now+86400,300,2},{0,-1},board_test::policy,{4,2},guard);
    Identity id{"test-device","test-host",60,900,"test-c1"};
    Session<MemoryStore> s(app,id);
    assert(app.begin());
    auto schedule=read("schedule"),command=read("command");
    command.replace(command.find("\"OFF\""),5,"\"ON\"");          // 夜間手動 ON
    src.adc=3500;                                                     // BRIGHTER_LOW：高 raw＝暗
    Incoming plan{Kind::Schedule,schedule.data(),int(schedule.size()),1};
    Incoming cmd{Kind::Command,command.data(),int(command.size()),0};
    std::string lastAck;
    unsigned reports=0;
    for (int i=0;i<8;i++) {
        clockMs=src.ms=i*1000+33; acq.refresh();
        const Incoming* in = withCommand ? (i==0?&plan:i==1?&cmd:nullptr) : nullptr;
        s.tick(src.ms,i?0:now,true,in,[&](Kind k,const std::string& b){ if(k==Kind::Ack) lastAck=b;
            if(!rgb && k==Kind::Telemetry) {
                JsonDocument doc; assert(!deserializeJson(doc,b));
                assert(doc["lamp_command"]=="OFF" && doc["lamp_feedback"]=="UNKNOWN");
                assert(doc["ambient_raw"]==3500 && doc["lamp_sensor_raw"]==3500);
                assert(doc["time_valid"]==true && doc["soil_raw"]==3500);
                assert(doc["temperature_c"]==25 && doc["humidity_pct"]==70);
                if(mode==1) std::cout<<"PACKET "<<b<<"\n";
                ++reports;
            }
            return true; });
    }
    GuardRecord rec{}; bool loaded=guard.loadGuard(rec);
    std::cout<<(rgb?"station_rgb ":"station_read")<<(withCommand?" +schedule+ON ":" idle        ")
             <<" pinON="<<pin.onWrites<<" pinOFF="<<pin.offWrites<<" requested="<<app.requested()
             <<" blocked="<<app.blocked()<<" persistedLock="<<(loaded&&rec.locked)
             <<" ack="<<(lastAck.empty()?"-":lastAck.substr(lastAck.find("\"result\""),40))<<"\n";
    if(!rgb) {
        assert(!pin.onWrites && !pin.offWrites && !app.requested() && reports && screen.frames==8);
        assert(original==disk.data);
        if(mode) return !app.blocked() || lastAck.find("REJECTED")==std::string::npos;
    }
    return pin.onWrites || app.requested() || !loaded || rec.locked!=rgb ||
        app.blocked()!=rgb || (withCommand && lastAck.find("REJECTED")==std::string::npos);
}
int main(){ int on=0; for(bool rgb:{false,true}) for(bool c:{false,true}) on+=run(rgb,c);
    for(int mode=1;mode<=4;++mode) on+=run(false,true,mode);
    return on; }
