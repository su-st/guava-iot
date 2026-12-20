// 板端 Session 待送事件：非終態事件在 backlog>=8 時被丟棄後是否補報（對照 Python N01）。
// 編譯（審查副本根目錄）：g++ -std=c++17 -Icontracts/v1 -Ifirmware/guava_controller -I.venv/board-input
//   -I.venv/board-libs/esp32_mock/ArduinoJson/src <this> -o .venv/claude-backlog
#include "src/board/session.hpp"
#include "src/drivers/mock.hpp"
#include "fixture.hpp"
#include <cassert>
#include <iostream>
#include <map>
#include <vector>
using namespace guava; using namespace guava::board;
int main() {
    auto solar=board_test::schedule;
    MemoryStore store; Mock hw;
    Runtime<MemoryStore> app(hw,store,{solar.updated,solar.expires,300,2},{0,-1},board_test::policy,{4,2});
    assert(app.begin());
    Session<MemoryStore> s(app,{"sim-01","host-1",60,900});
    CacheImage saved{}; saved.latest=solar; assert(store.replaceVerified(saved));
    std::vector<std::string> sent; std::string lastStatus;
    auto tick=[&](int n,bool online,bool ambientOk){
        hw.injected.ambient={3000,ambientOk?Health::Valid:Health::Invalid,n*1000};
        hw.injected.lamp={2000,Health::Valid,n*1000};
        hw.injected.feedback=hw.requested?Feedback::On:Feedback::Off;
        s.tick(n*1000,n?0:solar.sent,online,nullptr,[&](Kind k,const std::string& b){
            JsonDocument j; deserializeJson(j,b);
            if (k==Kind::Event) sent.push_back(j["event_id"].as<std::string>()+" "+j["event_type"].as<std::string>()+" "+
                                               j["phase"].as<std::string>()+" r"+std::to_string(j["revision"].as<int>()));
            if (k==Kind::Status) lastStatus=b;
            return true; });
    };
    int n=0;
    tick(n++,true,true);                        // 上線、排程載入
    for (int c=0;c<5;++c) {                       // 離線期間主光故障／恢復循環，塞滿一般格
        tick(n++,false,false);
        for (int k=0;k<4;++k) tick(n++,false,true);
    }
    tick(n++,false,false);                        // 最後一次持續故障（DEGRADED）在一般格已滿時產生
    for (int k=0;k<3;++k) tick(n++,false,false);
    unsigned droppedOffline=s.dropped;
    for (int k=0;k<40;++k) tick(n++,true,false);  // 恢復連線 40 秒，故障持續
    std::map<std::string,std::vector<std::string>> byId;
    for (auto& e:sent) byId[e.substr(0,e.find(' '))].push_back(e.substr(e.find(' ')+1));
    std::cout<<"dropped(offline)="<<droppedOffline<<" dropped(total)="<<s.dropped<<"\n";
    for (auto& [id,v]:byId) { std::cout<<id.substr(id.rfind('-')+1)<<":"; for (auto& x:v) std::cout<<" ["<<x<<"]"; std::cout<<"\n"; }
    JsonDocument st; deserializeJson(st,lastStatus);
    std::cout<<"status.active="; serializeJson(st["active_event_ids"],std::cout);
    std::cout<<" error="<<st["error"].as<std::string>()<<"\n";
    // 判定：status 中仍在案的每個事件 ID，主機是否收過其內容
    int unseen=0;
    for (JsonVariant v:st["active_event_ids"].as<JsonArray>()) if (!byId.count(v.as<std::string>())) ++unseen;
    std::cout<<"active ids never delivered="<<unseen<<"\n";
    int orphan=0;
    for (auto& pair:byId) {
        const auto& v=pair.second;
        if (v.front().find(" r1")==std::string::npos) ++orphan;
        assert(v.size()<=2);
        if(v.size()==2) assert(v.back().find(" r2")!=std::string::npos);
    }
    std::cout<<"orphan="<<orphan<<"\n";
    // 長期壅塞，跨過時鐘 TTL，重連第一筆須是 CRITICAL。所有終態須有同案起點。
    sent.clear();
    unsigned peak=0;
    for(int k=0;k<5000;++k) {
        tick(n++,false,k%5!=0);
        peak=std::max(peak,s.queued());
        assert(peak<=22);
    }
    for(int k=0;k<40;++k) tick(n++,true,false);
    assert(!sent.empty() && sent.front().find("TIME_FAULT")!=std::string::npos);
    assert(!s.queued());
    for(auto& e:sent) {
        auto& history=byId[e.substr(0,e.find(' '))];
        assert(e.find(history.empty()?" r1":" r2")!=std::string::npos);
        history.push_back(e);
        assert(history.size()<=2);
    }
    std::cout<<"5000 ticks peak="<<peak<<" drained=0 critical first OK\n";
    return unseen || orphan;
}
