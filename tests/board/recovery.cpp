#include "src/board/session.hpp"
#include "src/drivers/mock.hpp"
#include "fixture.hpp"
#include <cassert>
#include <iostream>
#include <map>

using namespace guava;
using namespace guava::board;
int main() {
    auto solar=board_test::schedule;
    for(auto& day:solar.days) day.cwa={};
    MemoryStore store;
    Mock hw;
    Runtime<MemoryStore> app(hw,store,{solar.updated,solar.expires,300,2},{0,-1},board_test::policy,{4,2});
    assert(app.begin());
    Session<MemoryStore> s(app,{"sim-01","host-1",60,900});
    // 一個持續的官方資料故障加四次網路失聯／恢復，讓最後的恢復遇上滿佇列。
    CacheImage saved{};
    saved.latest=solar;
    assert(store.replaceVerified(saved));
    std::map<std::string,std::string> latest;
    for (int n=0;n<=14;++n) {
        hw.injected.ambient={3000,Health::Valid,n*1000};
        hw.injected.lamp={2000,Health::Valid,n*1000};
        hw.injected.feedback=Feedback::Off;
        assert(s.tick(n*1000,n?0:solar.sent,n>=8 || n%2==0,nullptr,
            [&](Kind k,const std::string& b) {
                if (n<=8) return false;
                if (k==Kind::Event) {
                    JsonDocument j;
                    assert(!deserializeJson(j,b));
                    latest[j["event_id"].as<std::string>()]=j["phase"].as<std::string>();
                }
                return true;
            }));
    }
    int active=0,recovered=0;
    for (auto& row:latest) (row.second=="RECOVERED"?recovered:active)++;
    std::cout<<"active="<<active<<" recovered="<<recovered<<" expected active=1 recovered=4\n";
    return active==1 && recovered==4 ? 0:1;
}
