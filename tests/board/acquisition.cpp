#include "src/board/acquisition.hpp"
#include "src/board/soil.hpp"
#include "src/board/runtime.hpp"
#include "fixture.hpp"
#include "src/drivers/mock.hpp"
#include <cassert>
#include <iostream>
using namespace guava;
using namespace guava::board;
struct Fake final:SensorSource {
    int64_t ms=1254;
    int64_t nowMs() override { return ms; }
    Sample readAdc(AdcChannel) override { return {3200,Health::Valid,ms}; }
    DhtSamples readDht() override { return {}; }
};
int main() {
    Fake source;
    SensorProfile profile{4095,LightDirection::BrighterLower,3000,6000};
    SensorAcquisition a(source,profile,{1000,2500});
    ReadOnlyBench hw(a);
    assert(a.refresh() && a.poll(1254).ambient.value==895);
    assert(hw.poll(1254).ambient.value==3200 && !hw.requestLamp(true,1));
    assert(hw.poll(1253).ambient.health==Health::Invalid);
    assert(hw.poll(4255).ambient.health==Health::Stale);
    MemoryStore mem;
    auto s=board_test::schedule;
    s.settings.inverted=true;
    Runtime<MemoryStore> app(hw,mem,{s.updated,s.expires,300,2},{0,-1},board_test::policy,{4,2});
    assert(app.begin() && app.cycle(1254,s.sent,false,&s,[](const Transition&){}));
    assert(app.frame().ambient.value==3200 && app.frame().ambient.sampled_ms==1254);
    assert(app.state().effective==Health::Valid && !app.requested());
    // A 尚未提供光學確認，另以獨立 Mock 測試有 OFF 證據時的方向。
    Mock mock;
    mock.injected=hw.poll(1254);
    mock.injected.feedback=Feedback::Off;
    MemoryStore other;
    Runtime<MemoryStore> sim(mock,other,{s.updated,s.expires,300,2},{0,-1},board_test::policy,{4,2});
    assert(sim.begin() && sim.cycle(1254,s.sent,false,&s,[](const Transition&){}));
    assert(sim.state().dark_since_ms==1254 && !sim.requested());
    SoilProfile soil;
    Sample reading{300,Health::Valid,10};
    float pct=0;
    assert(!soil.relative(reading,pct));
    soil={Probe::ResistiveFork,Probe::ResistiveFork,WetDirection::Lower,400,200,4095};
    assert(soil.relative(reading,pct) && pct==50);
    soil.installed=Probe::CapacitiveV12;
    assert(!soil.relative(reading,pct));
    soil.calibrated=soil.installed;
    soil.wetter=WetDirection::Higher;
    assert(!soil.relative(reading,pct));
    std::swap(soil.dry,soil.wet);
    assert(soil.relative(reading,pct) && pct==50);
    assert(!soil.relative({300,Health::Stale,10},pct));
    assert(!soil.relative({500,Health::Valid,10},pct));
    std::cerr<<"sampling, direction, soil OK\n";
    // 每列只有單調時間與原始 ADC，人工標記不進入判斷。
    int64_t t,x,y;
    float v,w;
    while (std::cin>>t>>x>>y>>v>>w) {
        SensorSampler sampler(profile);
        RawSensorFrame raw;
        raw.ambient={v,Health::Valid,x};
        raw.lamp={w,Health::Valid,y};
        sampler.update(raw);
        auto frame=rawFrame(sampler,t);
        assert(frame.ambient.value==v && frame.lamp.value==w);
        std::cout<<(frame.ambient.health==Health::Valid)<<" "<<(frame.lamp.health==Health::Valid)<<"\n";
    }
}
