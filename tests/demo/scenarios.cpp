// 展示站端到端離線情境：假感測與假 GPIO，其餘沿用正式解碼、會話、核心與 A 驅動（含待 A 確認的修改檔）。
// 時間、ADC 與排程皆為合成，不可作為實測證據。輸出封包供 verify.py 以共同契約與通知政策複核。
#include "src/board/demo.hpp"
#include <esp32_relay_output.hpp>
#include <fstream>
#include <iostream>
#include <iterator>
using namespace guava;
using namespace guava::board;
namespace {
int64_t T=0;
int64_t mono() { return T; }
int failures=0;
std::string plan;
void check_(bool ok,const char* what) { if (!ok) { ++failures; std::cerr<<"FAIL "<<what<<"\n"; } }
constexpr int64_t sunset=1797931140;  // 2026-12-22T17:19:00+08:00
constexpr int64_t sunrise=1797978900; // 2026-12-23T06:35:00+08:00
constexpr int margin=1800;

struct World final : SensorSource {
    float ambient=1800, dark=3300, bright=1200;
    bool ambientIn=true, lampIn=true, broken=false;
    float pulled=-1; // 燈旁拔線時的固定讀值；負值沿用 T7 浮接範圍
    bool inverted=false; // 模擬「主動輸出 OFF 仍亮、高阻才滅」。跳帽誤插 L 且 IN 下拉時高阻也關不掉，不在此模型內。外部電阻使高阻時不動作
    int loose=0;
    bool pin() const {
        const auto& c=lamp_stub::calls;
        for (size_t i=c.size();i--;) if (c[i].kind=='W' && c[i].pin==25) return c[i].value==HIGH; // 高電位動作，跳帽 H
        return false;
    }
    bool driven() const {
        const auto& c=lamp_stub::calls;
        for (size_t i=c.size();i--;) if (c[i].kind=='M') return c[i].value==OUTPUT;
        return false;
    }
    bool lit() const { return driven() && !broken && pin()!=inverted; }
    int64_t nowMs() override { return T; }
    // A 的 T7 實測浮接範圍：環境端 0～205，燈旁端 103～443。
    Sample readAdc(AdcChannel c) override {
        loose=(loose+37)%206;
        float v=2100;
        if (c==AdcChannel::Ambient) v=ambientIn?ambient:loose;
        if (c==AdcChannel::Lamp) v=!lampIn?(pulled>=0?pulled:103+loose):lit()?bright:dark;
        return {v,Health::Valid,T};
    }
    DhtSamples readDht() override { return {{25,Health::Valid,T},{60,Health::Valid,T}}; }
};
struct Screen final : DisplayOutput { std::string reason; void show(const OledFrame& f) override { reason=f.rows[7]; } };

struct Rig {
    std::string name;
    int64_t start;
    World world;
    Esp32RelayOutput relay{false}; // 依 A 12/22 實測
    Screen screen;
    OpticalProfile optics;
    LampDriver lamp;
    HardwareAdapter adapter;
    DemoHardware hw;
    MemoryStore store;
    Runtime<MemoryStore> app;
    Session<MemoryStore> session;
    std::vector<std::string> events;
    std::string ack, telemetry, lastCommand;
    void resend() {
        auto body=lastCommand;
        ack.clear();
        Incoming in{Kind::Command,body.data(),int(body.size()),0};
        step(&in);
    }
    bool mode(const char* want) const { return telemetry.find(std::string("\"mode\":\"")+want+"\"")!=std::string::npos; }
    bool online=true, first=true, sync=true, locked=false;
    int64_t serial=0, cap=0, syncNow=0;
    static OpticalProfile shielded() {
        OpticalProfile p{};
        p.approved=p.ambient_independent=true; p.adc_max=4095; p.disconnected_max=443;
        p.on_min=800; p.on_max=1600; p.off_min=2400; p.off_max=3900;
        p.settle_ms=300; p.max_age_ms=1500; p.max_pair_skew_ms=0; p.max_gap_ms=1500; p.required_samples=3;
        return p;
    }
    static MemoryStore guarded(int reset) { MemoryStore m; m.guard.locked=!cleanStart(reset); return m; } // 與 main.cpp 相同
    static DemoGate allowed() { DemoGate g; g.supervised=g.lowVoltageOnly=g.bootOffVerified=true; g.maxOnMs=600000; return g; }
    Rig(std::string n,int64_t at,DemoGate g=allowed(),int64_t manual=0,int reset=powerOnReset,OpticalProfile p=shielded())
        : name(std::move(n)),start(at),optics(p),lamp(relay,mono,optics),
          adapter(world,{4095,LightDirection::BrighterLower,1500,6000},{200,2500},lamp,screen),hw(adapter,g,optics),
          store(guarded(reset)),app(hw,store,{at-86400,at+864000,14400,2},{margin,-1},{0,0,20,10,5,600,5,3},{5,3}),
          session(app,Identity{"dev-"+name,"demo-host",30,600,"demo-test"}) {
        T=0;
        lamp_stub::calls.clear();
        relay.beginOff();
        check(!world.pin(),"開機第一步為 OFF");
        check(lamp.begin(true) && app.begin(),"啟動");
        cap=manual;
        session.manual={manual>0,0,true};
    }
    void check(bool ok,const char* what) {
        if (!ok) { ++failures; std::cerr<<"FAIL "<<name<<" t="<<T/1000.0<<" "<<what<<"\n"; }
    }
    int64_t now() const { return start+T/1000; }
    bool has(const std::string& s) const { for (auto& e:events) if (e==s) return true; return false; }
    size_t count(const std::string& s) const { return std::count(events.begin(),events.end(),s); }
    void step(const Incoming* in=nullptr) {
        const bool ok=adapter.refresh();
        if (!ok) app.inhibit();
        if (hw.overtime(T)) app.inhibit();
        session.manual.limitS=hw.manualSeconds(T,cap); // 與 main.cpp 相同
        Incoming schedule{Kind::Schedule,plan.data(),int(plan.size()),1};
        session.tick(T,first && sync?start:syncNow,online,first?&schedule:in,[&](Kind k,const std::string& body) {
            std::cout<<"PACKET "<<name<<" "<<now()<<" "<<route(k).topic<<" "<<body<<"\n";
            JsonDocument j;
            check(!deserializeJson(j,body),"JSON");
            if (k==Kind::Ack) ack=std::string(j["result"].as<const char*>())+"/"+j["reason"].as<const char*>();
            if (k==Kind::Telemetry) telemetry=body;
            if (k==Kind::Event) events.push_back(std::string(j["event_type"].as<const char*>())+"/"+
                j["phase"].as<const char*>()+"/"+j["decision_reason"].as<const char*>());
            return true;
        });
        syncNow=0;
        first=false;
        if (hw.litWhileLocked(T,app.blocked())) relay.release(); // 與 main.cpp 相同
        check(world.pin()==app.requested(),"腳位與目標一致");
        T+=100;
    }
    void run(double seconds) { for (int n=int(seconds*10);n-->0;) step(); }
    void command(const char* op,int lease) {
        JsonDocument j;
        const auto t=now();
        j["schema_version"]="1.1"; j["device_id"]="esp01"; j["site_id"]="sim-site"; j["data_source"]="measured";
        j["boot_id"]="demo-host"; j["seq"]=1797931000000+ ++serial; /* C 以毫秒作序號 */ j["timestamp"]=iso(t); j["time_valid"]=true; j["kind"]="command";
        j["target_boot_id"]="dev-"+name; j["command_id"]="c-"+std::to_string(1797931000000+serial); j["command_seq"]=1797931000000+serial;
        j["operation"]=op; j["expires_at"]=iso(t+30);
        if (lease) j["lease_until"]=iso(t+lease); else j["lease_until"]=nullptr;
        std::string body;
        serializeJson(j,body);
        ack.clear();
        lastCommand=body;
        Incoming in{Kind::Command,body.data(),int(body.size()),0};
        step(&in);
    }
    bool on() const { return world.pin(); }
    ~Rig() { std::cerr<<name<<" 完成，事件 "<<events.size()<<"\n"; }
};
const std::string darkOn="LAMP_ON/REQUESTED/DARK_CONFIRMED", brightOff="LAMP_OFF/REQUESTED/BRIGHT_CONFIRMED";

void video() { // 老師要求的主流程
    Rig r("video",sunset-60);
    r.world.ambient=3400;
    r.run(55);
    r.check(!r.on(),"日落前即使很暗也不開燈");
    r.run(10);
    r.check(r.on() && r.has("LAMP_ON/REQUESTED/SUNSET_REACHED"),"到達日落才開燈，原因為日落");
    r.world.ambient=1800;
    r.run(15);
    r.check(!r.on() && r.has(brightOff),"光照恢復後關燈");
    r.world.ambient=3400;
    r.run(15);
    r.check(!r.on(),"低光未達持續時間不開燈");
    r.run(10);
    r.check(r.on() && r.has(darkOn),"低光持續後開燈，原因為光照");
    r.world.ambient=1800;
    r.run(15);
    r.check(!r.on(),"拔線前燈為關閉");
    JsonDocument j;
    deserializeJson(j,r.telemetry);
    r.check(j["soil_raw"]==2100 && j["temperature_c"]==25 && j["humidity_pct"]==60 && j["soil_relative_pct"].isNull(),
            "遙測含土壤原值與溫濕度");
    r.world.ambientIn=false;
    r.run(8);
    r.check(r.on() && !r.app.blocked(),"拔線後備援開燈且不誤鎖");
    r.check(r.has("AMBIENT_FAULT/DEGRADED/AMBIENT_UNAVAILABLE") && r.has("LAMP_ON/REQUESTED/CWA_S0"),"備援事件");
    r.check(r.screen.reason=="R:S0","OLED 顯示 S0");
    r.run(60);
    r.check(r.on() && r.count("AMBIENT_FAULT/DEGRADED/AMBIENT_UNAVAILABLE")==1,"持續故障不重複通報");
    r.world.ambientIn=true;
    r.run(20);
    r.check(!r.on() && r.has("AMBIENT_FAULT/RECOVERED/CLEARED"),"接回後恢復正常");
    r.check(!r.app.blocked() && !r.session.dropped,"全程無鎖定與遺漏");
}
void whileOn() { // 燈亮時拔線、斷網
    Rig r("unplugon",sunset+600);
    r.world.ambient=3400;
    r.run(25);
    r.check(r.on(),"開燈");
    r.online=false;
    r.world.ambientIn=false;
    r.run(30);
    r.check(r.on() && !std::strcmp(r.app.decision().strategy,"S0"),"斷網且拔線仍以有效排程備援");
    const auto sent=r.events.size();
    r.online=true;
    r.run(3);
    r.check(r.events.size()>sent && r.has("AMBIENT_FAULT/DEGRADED/AMBIENT_UNAVAILABLE"),"重連補送");
}
void lampFaults() {
    for (int kind=0;kind<3;++kind) {
        Rig r("lamp"+std::to_string(kind),sunset+600);
        r.world.ambient=3400;
        if (kind==0) r.world.broken=true;
        if (kind==2) r.world.dark=4095;
        r.run(25);
        if (kind==1) { r.check(r.on(),"開燈"); r.world.lampIn=false; }
        r.run(10);
        r.check(!r.on() && r.app.blocked(),kind==0?"燈未亮即鎖定":kind==1?"拔燈旁感測器即關燈鎖定":"燈旁暗值飽和時拒絕開燈");
        r.check(r.events.size() && r.has("LAMP_FAULT/FAILED/FEEDBACK_UNCONFIRMED")+r.has("LAMP_FAULT/FAILED/FEEDBACK_MISMATCH")==1,"燈具故障事件");
        if (kind==0) r.check(r.has("LAMP_ON/FAILED/FEEDBACK_MISMATCH"),"開燈未確認事件");
        r.world.lampIn=true; r.world.broken=false; r.world.dark=3300;
        r.run(40);
        r.check(!r.on(),"未重新上電不自動恢復");
    }
}
// 12/23 核定的燈旁範圍：拔線 0、亮 300～600、滅 1000～2000。拔線讀值不是剛好 0 時也要關燈鎖定。
void lampPulled() {
    auto p=Rig::shielded();
    p.disconnected_max=0; p.on_min=300; p.on_max=600; p.off_min=1000; p.off_max=2000;
    for (float v:{0.f,1.f,18.f,39.f,299.f,300.f,368.f}) for (bool lit:{true,false}) {
        const bool caught=v<300 || !lit; // 落在亮燈範圍且燈亮時無從分辨，只能靠拔線讀值低於 300
        Rig r("pull"+std::to_string(int(v))+(lit?"on":"off"),sunset+600,Rig::allowed(),0,powerOnReset,p);
        r.world.bright=450; r.world.dark=1600; r.world.ambient=lit?3400:1200;
        r.run(25);
        r.check(r.on()==lit && !r.app.blocked(),"拔線前狀態");
        r.world.pulled=v; r.world.lampIn=false;
        int n=0;
        while (n<200 && !r.app.blocked()) { r.step(); ++n; }
        r.check(r.app.blocked()==caught,caught?"拔線應鎖定":"已知限制：讀值落在亮燈範圍");
        if (caught) r.check(n<=62 && !r.on(),"約 6 秒內關燈並鎖定");
        std::cerr<<"拔線讀值 "<<v<<(lit?" 燈亮":" 燈滅")<<"："<<(r.app.blocked()?"鎖定，秒數 ":"未鎖定，已觀察 ")<<n/10.0<<"\n";
        if (!caught) continue;
        r.world.ambient=3400;
        r.run(40);
        r.check(!r.on() && r.app.blocked(),"鎖定後即使變暗也不再開燈");
    }
}
void gates() {
    for (int kind=0;kind<4;++kind) {
        auto g=Rig::allowed();
        if (kind==0) g.supervised=false;
        if (kind==1) g.lowVoltageOnly=false;
        if (kind==2) g.bootOffVerified=false;
        if (kind==3) g.maxOnMs=DemoGate::limitMs+1;
        Rig r("gate"+std::to_string(kind),sunset+600,g);
        r.world.ambient=3400;
        r.run(40);
        bool ever=false;
        for (auto& c:lamp_stub::calls) ever|=c.kind=='W' && c.value==HIGH;
        r.check(!ever,"閘門未全開時從未輸出 ON");
        r.check(r.has("LAMP_ON/FAILED/DRIVER_REJECTED"),"拒絕開燈有失敗事件");
    }
    auto g=Rig::allowed();
    g.maxOnMs=30000;
    Rig r("overtime",sunset+600,g);
    r.world.ambient=3400;
    r.run(45);
    r.check(r.on(),"上限內亮燈");
    r.run(20);
    r.check(!r.on() && r.app.blocked(),"超過單次上限即關燈鎖定");
}
void invalidTime() {
    Rig r("noclock",sunset+600);
    r.sync=false;
    r.world.ambient=3400;
    r.run(40);
    r.check(!r.on(),"未校時不開燈");
    Rig d("daytime",sunset-3600);
    d.world.ambientIn=false;
    d.run(40);
    d.check(!d.on() && d.has("AMBIENT_FAULT/DEGRADED/AMBIENT_UNAVAILABLE"),"白天拔線只通報不開燈");
}
void cutoff() {
    Rig r("cutoff",sunrise-margin-60);
    r.world.ambient=3400;
    r.run(40);
    r.check(r.on(),"清晨前開燈");
    r.run(30);
    r.check(!r.on() && r.has("LAMP_OFF/REQUESTED/CUTOFF_REACHED"),"接近日出關燈並記錄原因");
}
void covered() { // 記錄已知限制：完全飽和的遮光會走 S0
    Rig r("saturated",sunset+600);
    r.run(5);
    r.world.ambient=4095;
    r.run(10);
    r.check(r.on() && r.has("LAMP_ON/REQUESTED/CWA_S0") && !r.has(darkOn),"飽和遮光視為感測故障");
}
void phaseOne() {
    Rig r("manualoff",sunset+600);
    r.run(5);
    r.command("ON",60);
    r.run(3);
    r.check(!r.on() && r.ack=="REJECTED/MANUAL_DISABLED","預設拒絕網頁 ON");
    r.world.ambient=3400;
    r.run(25);
    r.check(r.on(),"拒絕命令不影響自動");
    r.command("OFF",600);
    r.run(3);
    r.check(!r.on() && r.ack=="APPLIED/TARGET_SET" && r.has("LAMP_OFF/REQUESTED/MANUAL"),"網頁 OFF 任何階段皆可用");
    r.run(30);
    r.check(!r.on() && r.mode("MANUAL"),"OFF 租期內自動不開燈");
    r.command("AUTO",0);
    r.check(r.ack=="APPLIED/TARGET_SET","AUTO 任何階段皆可用");
    r.run(25);
    r.check(r.on() && r.mode("AUTO") && r.count(darkOn)==2,"返回自動後依光照開燈");
}
void manualOn() {
    Rig r("manual",sunset+600,Rig::allowed(),120);
    r.run(5);
    r.command("ON",120);
    r.run(3);
    r.check(r.on() && r.ack=="APPLIED/TARGET_SET" && r.has("LAMP_ON/REQUESTED/MANUAL") && r.mode("MANUAL"),"手動 ON");
    r.command("AUTO",0);
    r.run(3);
    r.check(!r.on() && r.has("LAMP_OFF/REQUESTED/MANUAL_ENDED"),"返回自動並記錄原因");
    r.command("ON",121);
    r.check(!r.on() && r.ack=="REJECTED/LEASE_LIMIT","超過手動時限");
    r.command("ON",30);
    r.run(20);
    r.resend();
    r.check(r.on() && r.ack=="APPLIED/TARGET_SET","重複命令只回原結果");
    r.online=false; // 斷網也須在本機到期，重送不得延長
    r.run(12);
    r.check(!r.on(),"租期到期自動關燈");
    r.online=true;
    r.run(11);
    r.check(r.mode("AUTO") && r.count("LAMP_OFF/REQUESTED/MANUAL_ENDED")==2,"到期回 AUTO 並補送原因");
    r.command("OFF",600);
    r.run(1);
    r.command("ON",60);
    r.check(r.ack=="REJECTED/MANUAL_OFF_ACTIVE" && !r.on(),"手動 OFF 期間須先返回自動");
    r.command("AUTO",0);
    r.command("ON",60);
    r.run(2);
    r.check(r.on(),"返回自動後可手動 ON");
    r.world.ambientIn=false;
    r.run(8);
    r.check(r.on() && !std::strcmp(r.app.decision().strategy,"S0") && r.mode("AUTO"),"手動中拔線交回 S0");
    r.command("ON",60);
    r.check(r.ack=="REJECTED/AMBIENT_FAULT" && !std::strcmp(r.app.decision().strategy,"S0"),"感測故障拒絕手動 ON");
    r.check(!r.app.blocked(),"全程未鎖定");
}
void manualRefused() {
    Rig d("manualday",sunset-3600,Rig::allowed(),120);
    d.run(5);
    d.command("ON",60);
    d.run(3);
    d.check(!d.on() && d.ack=="REJECTED/NOT_NIGHT","白天拒絕");
    Rig n("manualnoclock",sunset+600,Rig::allowed(),120);
    n.sync=false;
    n.run(5);
    n.command("ON",60);
    n.run(3);
    n.check(!n.on() && n.ack=="REJECTED/TIME","時間無效拒絕");
    Rig l("manuallock",sunset+600,Rig::allowed(),120);
    l.world.broken=true;
    l.run(5);
    l.command("ON",60);
    l.run(10);
    l.check(!l.on() && l.app.blocked() && l.has("LAMP_ON/FAILED/FEEDBACK_MISMATCH"),"手動開燈未亮也會鎖定");
    l.world.broken=false;
    l.command("ON",60);
    l.run(3);
    l.check(!l.on() && l.ack=="REJECTED/SAFETY_LOCK","鎖定後拒絕");
    l.command("AUTO",0);
    l.run(3);
    l.check(l.app.blocked(),"AUTO 不能解除安全鎖");
    auto g=Rig::allowed();
    g.maxOnMs=30000;
    Rig s("manualstopped",sunset+600,g,20);
    s.world.ambient=3400;
    s.run(60);
    s.check(s.app.blocked() && !s.on(),"自動亮燈逾時停機");
    for (auto op:{"ON","OFF","AUTO"}) {
        s.command(op,*op=='A'?0:20);
        s.check(!s.on() && s.ack=="REJECTED/SAFETY_LOCK","停機鎖定仍明確回覆拒絕");
    }
}
void polarity() {
    for (int kind=0;kind<2;++kind) { // 0＝一般啟動，1＝異常重置後停在鎖定
        Rig r("polarity"+std::to_string(kind),sunset-7200,Rig::allowed(),0,kind?6:powerOnReset);
        r.world.inverted=true;
        r.check(r.world.lit(),"極性填反時開機即亮");
        r.run(10);
        r.check(r.app.blocked() && r.relay.released() && !r.world.lit(),"鎖定後仍亮即改高阻熄燈");
        r.world.ambientIn=false;
        r.run(30);
        r.check(!r.world.lit(),"高阻後不再驅動");
    }
    auto g=Rig::allowed();
    g.maxOnMs=30000;
    Rig s("polaritystop",sunset+600,g);
    s.world.ambient=3400;
    s.run(30);
    s.check(s.on() && !s.relay.released(),"正常亮燈不誤觸發");
    s.world.inverted=true; // 亮燈期間接線改變，停機後送 OFF 反而會亮
    s.world.bright=s.world.dark=1200;
    s.run(40);
    s.check(s.app.blocked() && s.relay.released(),"停機鎖定後也能獨立判讀並改高阻");
    Rig f("lockeddark",sunset+600);
    f.world.ambient=3400; f.world.broken=true;
    f.run(60);
    f.check(f.app.blocked() && !f.relay.released(),"鎖定且燈已滅時維持主動 OFF");
}
void abnormalReset() {
    for (int reason=0;reason<=10;++reason) {
        Rig r("reset"+std::to_string(reason),sunset+600,Rig::allowed(),120,reason);
        r.world.ambient=3400;
        r.run(60);
        const bool clean=reason==1 || reason==2;
        r.check(r.on()==clean && r.app.blocked()!=clean,"只有正常上電才可開燈");
        if (clean) continue;
        r.check(r.has("LAMP_FAULT/FAILED/GUARD_LOCK_RESTORED"),"異常重置須通報");
        for (auto op:{"ON","OFF","AUTO"}) { r.command(op,*op=='A'?0:60); r.run(1); }
        r.world.ambientIn=false;
        r.run(30);
        bool ever=false;
        for (auto& c:lamp_stub::calls) ever|=c.kind=='W' && c.value==HIGH;
        r.check(!ever && r.app.blocked(),"命令與備援都不能解除");
    }
}
void resync() {
    for (int d:{-2,-1,0,1,2}) {
        Rig r("resync"+std::to_string(d+2),sunset+600);
        r.world.ambient=3400;
        r.run(60.5);
        r.check(r.on(),"校時前亮燈");
        r.syncNow=r.now()+d;
        const auto before=r.app.time();
        r.step();
        r.check(r.on() && r.app.time()>=before && !r.app.timeRejected(),"小幅校時不倒退、不熄燈");
        r.run(30);
        r.check(r.on() && !r.has("TIME_FAULT/FAILED/CLOCK_INVALID"),"之後維持正常");
    }
    Rig r("rejected",sunset+600);
    r.world.ambient=3400;
    r.run(60);
    r.syncNow=r.now()-10;
    r.step();
    r.check(!r.on() && r.app.timeRejected(),"超出容許即失效並要求重新校時");
    r.syncNow=r.now();
    r.step();
    r.check(!r.app.timeRejected() && r.app.time()>0,"重新校時後恢復");
    r.run(30);
    r.check(r.on(),"恢復後可再開燈");
    Resync q;
    check_(!q.attempt(0),"未要求不重試");
    q.request();
    check_(q.attempt(5) && !q.attempt(6),"第一次立即");
    q.request();
    check_(!q.attempt(15004) && q.attempt(15005),"之後至少間隔 15 秒");
}
void skew() {
    for (int d=0;d<=3;++d) for (const char* op:{"ON","OFF","AUTO"}) {
        Rig r("skew"+std::to_string(d)+op,sunset+600,Rig::allowed(),120);
        r.run(5);
        r.start+=d;
        r.command(op,*op=='A'?0:*op=='O' && op[1]=='N'?120:600); // OFF 用滿 max_lease
        r.start-=d;
        r.check(r.ack==(d<=2?"APPLIED/TARGET_SET":"REJECTED/TIME"),"命令只容許早 2 秒");
        r.check(d>2 || *op=='A' || r.app.state().lease==r.app.time()+(op[1]=='N'?120:600),"租期長度不變");
    }
}
void ledger() {
    Rig r("ledger",sunset+600,Rig::allowed(),120);
    r.run(5);
    for (int i=0;i<128;++i) { r.command(i%2?"AUTO":"OFF",i%2?0:60); }
    r.world.ambient=3400;
    r.run(25);
    r.check(r.on(),"用滿 128 筆仍可自動開燈");
    r.command("ON",60);
    r.check(r.ack=="REJECTED/LEDGER_FULL" && r.on() && !r.app.blocked(),"額滿只拒絕 ON");
    r.command("OFF",60);
    r.run(2);
    r.check(!r.on() && r.ack=="APPLIED/TARGET_SET","額滿仍可 OFF");
    r.resend();
    r.check(r.ack=="APPLIED/TARGET_SET","額滿後重送回原結果");
    const auto old=r.lastCommand;
    r.command("AUTO",0);
    r.check(r.ack=="APPLIED/TARGET_SET","額滿仍可 AUTO");
    r.lastCommand=old;
    r.resend();
    r.check(r.ack=="REJECTED/SEQUENCE" && r.mode("AUTO"),"額滿後舊命令不可重放");
    r.run(25);
    r.check(r.on() && !r.app.blocked(),"之後自動仍正常");
}
void manualLimits() {
    Rig r("manualbudget",sunset+600,Rig::allowed(),120); // 單次亮燈上限 600 秒
    r.world.ambient=3400;
    r.run(520);
    r.check(r.on(),"自動已亮約 500 秒");
    r.command("ON",120);
    r.check(r.ack=="REJECTED/LEASE_LIMIT" && r.on(),"剩餘額度不足時拒絕，不等到鎖定");
    r.command("ON",60);
    r.run(3);
    r.check(r.ack=="APPLIED/TARGET_SET" && r.mode("MANUAL"),"額度內可接管");
    r.run(62);
    r.check(!r.app.blocked() && r.count("LAMP_OFF/REQUESTED/MANUAL_ENDED")==1,"到期回 AUTO 而非鎖定");
    r.run(25);
    r.check(r.on(),"仍暗則由自動重新開燈");
    Rig c("manualrenew",sunset+600,Rig::allowed(),120);
    c.run(5);
    int refused=0;
    for (int i=0;i<15;++i) { c.command("ON",120); refused+=c.ack=="REJECTED/LEASE_LIMIT"; c.run(60); }
    c.check(refused>0 && !c.app.blocked(),"連續續租不會越過亮燈上限");
    Rig e("manualcutoff",sunrise-margin-60,Rig::allowed(),120);
    e.run(5);
    e.command("ON",120);
    e.run(3);
    e.check(e.on(),"截止前手動 ON");
    e.run(60);
    e.check(!e.on() && e.has("LAMP_OFF/REQUESTED/CUTOFF_REACHED"),"夜間截止優先於手動時限");
}
}
int main(int argc,char** argv) {
    std::ifstream f(argc>1?argv[1]:"");
    plan={std::istreambuf_iterator<char>(f),{}};
    if (plan.empty()) { std::cerr<<"缺少排程\n"; return 2; }
    video(); whileOn(); lampFaults(); lampPulled(); gates(); invalidTime(); cutoff(); covered(); phaseOne(); manualOn(); manualRefused(); manualLimits();
    polarity(); abnormalReset(); resync(); skew(); ledger();
    std::cerr<<(failures?"FAILED ":"demo scenarios OK ")<<failures<<"\n";
    return failures!=0;
}
