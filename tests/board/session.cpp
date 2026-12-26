#include "src/board/session.hpp"
#include "src/board/guard_image.hpp"
#include "src/drivers/mock.hpp"
#include "fixture.hpp"
#include <fstream>
#include <cassert>
#include <iostream>
using namespace guava::board;
using namespace guava;
void checkGuards() {
    struct Disk {
        Image image{};
        bool corrupt=false;
        bool readImage(Image& out) { out=image; return true; }
        bool writeImage(Image in) {
            image=in;
            if (corrupt) image[3]^=1;
            return true;
        }
    } disk;
    GuardSlot<Disk> slot(disk,123),other(disk,321);
    Monitor empty(slot);
    assert(empty.state().locked);
    GuardRecord r{-1,0,board_test::schedule.sent+60,false,false,true};
    assert(slot.saveGuard(r));
    Monitor restored(slot);
    assert(!restored.state().on && restored.state().manual==Operation::Off);
    assert(restored.state().lease==r.off_until && restored.state().ambient_failed);
    assert(Monitor(other).state().locked);
    disk.corrupt=true;
    assert(!slot.saveGuard(r) && Monitor(slot).state().locked);
}
void beforeSync(const Incoming& scheduleRx,const Incoming& commandRx,Identity cfg,int64_t now) {
    Backoff retry;
    assert(retry.attempt(0) && !retry.attempt(999) && retry.attempt(1000));
    assert(!retry.attempt(2999) && retry.attempt(3000));
    for (int i=0;i<10;++i) assert(retry.attempt(retry.due));
    assert(retry.delayMs==30000);
    Mock hw;
    MemoryStore mem;
    Runtime<MemoryStore> app(hw,mem,{now-1,now+86400,300,2},{0,-1},board_test::policy,{4,2});
    Session<MemoryStore> session(app,cfg);
    assert(app.begin());
    auto tick=[&](int n,const Incoming* in,int64_t sync) {
        hw.injected.ambient={100,Health::Valid,n*1000};
        hw.injected.lamp={100,Health::Valid,n*1000};
        hw.injected.feedback=Feedback::Off;
        assert(session.tick(n*1000,sync,true,in,[](Kind,const std::string&){return true;}));
    };
    tick(0,&scheduleRx,0);
    assert(app.version()<0 && !hw.requested);
    tick(1,&commandRx,0);
    tick(2,nullptr,now);
    assert(app.version()>=0 && !hw.requested);
    tick(3,&commandRx,0);
    assert(app.state().manual==Operation::None);
    std::string seen;
    for (int n=4;n<8;++n) {
        hw.injected.lamp.sampled_ms=hw.injected.ambient.sampled_ms=n*1000;
        assert(session.tick(n*1000,0,n>4,nullptr,[&](Kind k,const std::string& body) {
            assert(n>4);
            if (k==Kind::Event) {
                if (n==5) return false;
                seen+=body;
            }
            return true;
        }));
    }
    std::string status;
    assert(session.tick(19000,0,true,nullptr,[&](Kind k,const std::string& b) {
        if (k==Kind::Status) status=b;
        return true;
    }));
    assert(status.find("RECONCILE")!=std::string::npos);
    auto fault=seen.find("\"event_type\":\"OFFLINE\"");
    assert(fault!=std::string::npos && seen.find("\"phase\":\"RECOVERED\"")!=std::string::npos);
}
void fullLedger(const Incoming& scheduleRx,const std::string& original,Identity cfg,int64_t now) {
    Mock hw;
    MemoryStore mem;
    Runtime<MemoryStore> app(hw,mem,{now-1,now+86400,300,2},{0,-1},board_test::policy,{4,2});
    Session<MemoryStore> session(app,cfg);
    assert(app.begin());
    // 128 筆 ON 之後：第 129 筆 ON 只被拒絕，第 130 筆 OFF 與第 131 筆 AUTO 仍受理。
    std::string ack;
    auto send=[&](Kind k,const std::string& b){ if (k==Kind::Ack) ack=b; return true; };
    for (int n=0;n<=131;++n) {
        hw.injected.ambient={100,Health::Valid,n*1000};
        hw.injected.lamp={100,Health::Valid,n*1000};
        hw.injected.feedback=hw.requested?Feedback::On:Feedback::Off;
        JsonDocument doc;
        assert(!deserializeJson(doc,original));
        doc["timestamp"]=iso(now+n); doc["expires_at"]=iso(now+n+30); doc["lease_until"]=iso(now+n+300);
        doc["command_seq"]=n;
        doc["command_id"]="load-"+std::to_string(n);
        doc["operation"]=n==130?"OFF":n==131?"AUTO":"ON";
        if (n==131) doc["lease_until"]=nullptr;
        std::string raw;
        serializeJson(doc,raw);
        Incoming rx{Kind::Command,raw.data(),int(raw.size()),0};
        assert(session.tick(n*1000,n?0:now,true,n?&rx:&scheduleRx,send));
        if (n==128) assert(hw.requested);
        if (n==129) assert(hw.requested && ack.find("LEDGER_FULL")!=std::string::npos);
        if (n==130) {
            assert(!hw.requested && ack.find("APPLIED")!=std::string::npos && app.state().manual==Operation::Off);
            ack.clear();
            assert(session.tick(n*1000,0,true,&rx,send) && ack.find("APPLIED")!=std::string::npos); // QoS1 重送回原結果
        }
    }
    assert(!app.blocked() && app.state().manual==Operation::None && ack.find("APPLIED")!=std::string::npos);
}
std::string read(const char* file) {
    std::ifstream stream(file);
    assert(stream);
    return {std::istreambuf_iterator<char>(stream),{}};
}
int main(int argc,char** argv) {
    checkGuards();
    Identity cfg{"sim-01","host-1",60,900};
    auto cmd=read("contracts/v1/examples/valid/command.json");
    auto raw=read("contracts/v1/examples/valid/schedule.json");
    Snapshot s;
    Order order;
    assert(decode(Kind::Command,cmd.data(),cmd.size(),0,cfg,board_test::schedule.sent,s,order));
    assert(decode(Kind::Schedule,raw.data(),raw.size(),1,cfg,board_test::schedule.sent,s,order));
    Mock hw;
    MemoryStore memory;
    auto now=board_test::schedule.sent;
    Runtime<MemoryStore> app(hw,memory,{now-100,now+86400,300,2},{0,-1},board_test::policy,{4,2});
    assert(app.begin());
    Session<MemoryStore> session(app,cfg);
    std::cout<<session.will()<<'\n';
    auto send=[](Kind,const std::string& b){std::cout<<b<<'\n';return true;};
    if (argc>1) raw=read(argv[1]);
    Incoming scheduleRx{Kind::Schedule,raw.data(),int(raw.size()),1};
    Incoming orderRx{Kind::Command,cmd.data(),int(cmd.size()),0};
    beforeSync(scheduleRx,orderRx,cfg,now);
    fullLedger(scheduleRx,cmd,cfg,now);
    auto tick=[&](int t,const Incoming* in,Health h=Health::Valid,Feedback feedback=Feedback::Off) {
        hw.injected.ambient={100,h,t*1000};
        hw.injected.lamp={100,Health::Valid,t*1000};
        hw.injected.feedback=feedback;
        assert(session.tick(t*1000,t==0?now:0,true,in,send));
    };
    tick(0,&scheduleRx);
    assert(app.version()==s.version);
    if (argc>2) {
        std::string line; int i=0;
        while (std::getline(std::cin,line)) {
            Incoming in{line[0]=='s'?Kind::Schedule:Kind::Command,line.data()+1,int(line.size()-1),0};
            tick(++i,&in);
            std::cerr<<session.invalid<<" "<<hw.calls<<" "<<app.version()<<"\n";
        }
        return 0;
    }
    tick(1,&orderRx);
    assert(app.state().manual==Operation::Off);
    tick(2,&orderRx);
    assert(!app.decision().command_accepted && hw.calls==1);
    orderRx.retain=1;
    tick(3,&orderRx);
    assert(session.invalid==1);
    tick(4,nullptr,Health::Invalid);
    for(int t=5;t<9;++t) tick(t,nullptr);
    tick(300,nullptr);
    assert(!session.dropped && !hw.requested);
}
