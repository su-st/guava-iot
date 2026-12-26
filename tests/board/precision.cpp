#include "src/core/shadow.hpp"
#include "src/board/decode.hpp"
#include <iostream>
#include <cassert>
#include <string>
using namespace guava;
using namespace guava::board;
int main() {
    int64_t sunset,dark,ready,stop,now;
    double offset;
    while (std::cin>>sunset>>offset>>dark>>ready>>stop>>now) {
        std::string line;
        std::getline(std::cin,line);
        Plan p{};
        p.night=taipeiStart(sunset);
        p.cwa=p.field={sunset,stop,stop+100,true};
        p.settings.forecast={p.night,sunset-3600,dark,ready,ready,offset,NormalSource::Field};
        Input i{};
        i.clock=true;
        i.now=sunset;
        Policy policy{0,1,120,60,60,900,3};
        auto pair=Shadows{}.evaluate(i,p,policy,{},true,false);
        Snapshot s{};
        Order order;
        bool ok=decode(Kind::Schedule,line.data(),line.size(),1,{"sim-01","host-1",60,900},now,s,order);
        if (ok) assert(s.settings.forecast.offset_min==offset);
        std::cout<<p.predictedReady(120)<<" "<<pair.s1.available<<" "<<ok<<"\n";
    }
}
