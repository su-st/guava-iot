#if !defined(GUAVA_MOCK_ONLY) || GUAVA_MOCK_ONLY != 1 || !defined(ARDUINO_ARCH_ESP32)
#error "Only the isolated ESP32 mock build is permitted"
#else
#include <Arduino.h>
#include <esp_timer.h>
#include "src/board/runtime.hpp"
#include "src/board/esp_ports.hpp"
#include "src/drivers/mock.hpp"
#include "fixture.hpp"

namespace {
using namespace guava;
using namespace guava::board;
using board_test::schedule;
Mock hardware;
Link linkState;
MemoryStore memory;
// 所有時限只用於合成資料。無 GPIO、網路、正式時鐘或實體儲存。
Runtime<MemoryStore> controller(hardware,memory,
    {schedule.updated,schedule.expires,300,2},{0,-1},board_test::policy,{4,2});
int64_t started=0, previous=-1;
}

void setup() {
    controller.begin(); // 第一筆驅動請求固定為 OFF
    started=esp_timer_get_time();
    Serial.begin(115200);
}

void loop() {
    const int64_t second=(esp_timer_get_time()-started)/1000000;
    if (second==previous) { delay(1); return; }
    previous=second;
    auto& sample=hardware.injected;
    sample.ambient={schedule.settings.minimum,Health::Valid,second*1000};
    // 獨立腳本刻意維持熄滅回饋，模擬開燈後沒有光。絕不從命令推斷已亮。
    sample.lamp={0,Health::Valid,second*1000};
    sample.feedback=Feedback::Off;
    controller.cycle(second*1000,second==0 ? schedule.sent : 0,linkState.ready(),
                     second==0 ? &schedule : nullptr,[](const Transition& event) {
        Serial.printf("[SIM] %s %s\n",event.type,event.phase);
    });
}
#endif
