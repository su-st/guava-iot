#include "src/board/guard_image.hpp"
#include "src/core/monitor.hpp"
#include <cassert>
#include <iostream>
using namespace guava;
using namespace guava::board;
int main() {
    FirstUse approval{77,3,false,true,false};
    assert(!provisionBlank(77,3,false,approval));
    approval.authorized=true;
    assert(!provisionBlank(78,3,false,approval) && !provisionBlank(77,4,false,approval));
    assert(!provisionBlank(77,3,true,approval));
    failOpen=true;
    assert(!provisionBlank(77,3,false,approval));
    failOpen=false;
    nvs_handle_t handle{};
    assert(nvs_open("guava-read",NVS_READWRITE,&handle)==ESP_OK);
    nvs_close(handle); // 建立命名空間後、寫 blob 前中斷
    assert(!provisionBlank(77,3,false,approval));
    persisted.clear(); // 另一塊全新模擬板
    failCommit=true;
    assert(!provisionBlank(77,3,false,approval));
    failCommit=false;
    // 已建立命名空間，寫入未完成。不得再把它當成新板。
    assert(!provisionBlank(77,3,false,approval));
    NvsBackend broken("guava-read");
    NvsGuard interrupted(broken,binding(77,3,false));
    assert(Monitor(interrupted).state().locked);
    persisted.clear(); // 以下為另一塊全新模擬板
    assert(provisionBlank(77,3,false,approval));
    NvsBackend fresh("guava-read");
    NvsGuard ok(fresh,binding(77,3,false)), foreign(fresh,binding(78,3,false));
    assert(!Monitor(ok).state().locked && Monitor(foreign).state().locked);
    State fault{};
    fault.locked=true;
    assert(ok.saveGuard(checkpoint(fault)));
    assert(!provisionBlank(77,3,false,approval) && Monitor(ok).state().locked);
    persisted["guava-read"].pop_back();
    assert(!provisionBlank(77,3,false,approval) && Monitor(ok).state().locked);
    persisted.clear(); // 下一組獨立的記憶體替身
    std::cout<<"first-use authorization, device binding, no overwrite OK\n";
    NvsBackend io("guava-read"),rgb("guava-rgb");
    NvsGuard guard(io,3),other(rgb,3),wrong(io,4);
    assert(Monitor(guard).state().locked && persisted.empty());
    GuardRecord record{-1,0,1797931830,false,false,true};
    assert(guard.saveGuard(record));
    NvsBackend reopened("guava-read");
    NvsGuard reboot(reopened,3);
    Monitor m(reboot);
    assert(!m.state().on && m.state().manual==Operation::Off && m.state().ambient_failed);
    assert(Monitor(other).state().locked && Monitor(wrong).state().locked);
    failCommit=true;
    assert(!reboot.saveGuard(checkpoint(State{})));
    GuardRecord restored{};
    assert(reboot.loadGuard(restored) && restored==record);
    persisted["guava-read"].pop_back();
    assert(Monitor(reboot).state().locked);
    std::cout<<"NVS stub: blank, restart OFF, namespaces, profile, commit failure, truncation OK\n";
}
