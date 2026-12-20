#if !defined(GUAVA_MOCK_ONLY) || GUAVA_MOCK_ONLY != 1 || !defined(ARDUINO_ARCH_ESP32)
#error "Only the isolated ESP32 mock build is permitted"
#else
#include <Arduino.h>
#include <esp_timer.h>
#include <esp_system.h>
#include "src/board/runtime.hpp"
#include "src/board/network.hpp"
#include "src/board/guard_image.hpp"
#include "src/drivers/mock.hpp"
#include "fixture.hpp"
#ifdef GUAVA_A_BENCH
#include "src/board/acquisition.hpp"
#include <esp32_sensor_source.hpp>
#endif
SET_LOOP_TASK_STACK_SIZE(16384)

namespace {
using namespace guava;
using namespace guava::board;
using board_test::schedule;
int64_t started=0, previous=-1;
#ifdef GUAVA_A_BENCH
int64_t elapsedMs() { return (esp_timer_get_time()-started)/1000; }
Esp32SensorSource source(elapsedMs); // 刻意不呼叫 begin(true)
SensorAcquisition inputs(source,{4095,LightDirection::BrighterLower,3000,6000},{1000,2500});
ReadOnlyBench hardware(inputs);
#else
Mock hardware;
#endif
Network network;
// 預設建置沒有實驗網路設定，未提供者永不啟動無線電。
const Lab* lab=nullptr;
MemoryStore memory;
// 所有時限只用於合成資料。無 GPIO、網路、正式時鐘或實體儲存。
using Controller=Runtime<MemoryStore>;
Controller* controller=nullptr;
Session<MemoryStore>* session=nullptr;
}

const Lab* guavaLab() __attribute__((weak));
void setup() {
#ifndef GUAVA_A_BENCH
    lab=guavaLab ? guavaLab() : nullptr;
#endif
    static Controller app(hardware,memory,
        lab ? lab->clock : ClockPolicy{schedule.updated,schedule.expires,300,2},
        {0,-1},board_test::policy,{4,2});
    controller=&app;
    bool safe=app.begin(); // 第一筆驅動請求固定為 OFF
    started=esp_timer_get_time();
    Serial.begin(115200);
    Identity id=lab ? lab->identity : Identity{"sim-01","host-1",60,900};
    if (lab) {
        // 每次冷啟動建立新代次。由組員透過本地序列埠帶外交接給 C。
        char boot[40]{};
        snprintf(boot,sizeof boot,"sim-%08lx%08lx%08lx%08lx",
                 (unsigned long)esp_random(),(unsigned long)esp_random(),
                 (unsigned long)esp_random(),(unsigned long)esp_random());
        id.deviceBoot=boot;
        Serial.printf("[SIM] boot=%s\n",boot);
    }
    static Session<MemoryStore> engine(app,id);
    session=&engine;
    if (safe && lab && !network.begin(*lab,engine.will())) Serial.println("[SIM] NETWORK_DISABLED");
}

void loop() {
#ifdef GUAVA_A_BENCH
    if (elapsedMs()==previous) { delay(1); return; }
    if (!inputs.refresh()) controller->inhibit();
    auto stamp=elapsedMs();
    if (previous>=0 && stamp-previous<100) { delay(1); return; }
    previous=stamp;
    controller->cycle(stamp,0,false,nullptr,[](const Transition&){});
#else
    const int64_t second=(esp_timer_get_time()-started)/1000000;
    if (second==previous) { delay(1); return; }
    previous=second;
    auto& sample=hardware.injected;
    sample.ambient={schedule.settings.minimum,Health::Valid,second*1000};
    // 獨立腳本刻意維持熄滅回饋，模擬開燈後沒有光。絕不從命令推斷已亮。
    sample.lamp={0,Health::Valid,second*1000};
    sample.feedback=Feedback::Off;
    if (!lab) {
        controller->cycle(second*1000,second==0 ? schedule.sent : 0,false,
                         second==0 ? &schedule : nullptr,[](const Transition& event) {
            Serial.printf("[SIM] %s %s\n",event.type,event.phase);
        });
        return;
    }
    const auto sync=network.poll(second*1000);
    network.receive([&](const Incoming* msg) {
        session->tick(second*1000,sync,network.ready(),msg,[](Kind k,const std::string& body) {
            return network.send(k,body);
        });
    });
#endif
}
#endif
