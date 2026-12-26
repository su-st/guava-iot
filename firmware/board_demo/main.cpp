// 有人看管的低壓繼電器展示站。安全鎖只存記憶體，重新上電即解除，不得作為正式韌體。
#if !defined(GUAVA_MEASURED) || !defined(GUAVA_DEMO_RELAY) || defined(GUAVA_MOCK_ONLY) || defined(GUAVA_WS2812) || defined(GUAVA_RGB_BENCH)
#error "Supervised low-voltage relay demo only"
#endif
#if !__has_include(<esp32_relay_output.hpp>)
#error "A 尚未確認並套用 docs/team/demo/A_relay_feedback.patch"
#endif
#include <Arduino.h>
#include <WiFi.h>
#include <ArduinoJson.h>
#include <DHT.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <esp32_oled_output.hpp>
#include <esp_timer.h>
#include <esp_system.h>
#include <esp32_sensor_source.hpp>
#include <esp32_relay_output.hpp>
#include "demo.hpp"
SET_LOOP_TASK_STACK_SIZE(16384)
using namespace guava;
using namespace guava::board;
#ifdef GUAVA_LOCAL_DEMO
#include <private_demo.hpp>
#else
const Demo* localDemo() { return nullptr; } // 公開建置不碰 GPIO25，由外部電阻維持關閉
#endif
static_assert(ESP_RST_POWERON==powerOnReset && ESP_RST_EXT==externalReset,"reset reason mapping");
namespace {
int64_t monoMs() { return esp_timer_get_time()/1000; }
Network network;
MemoryStore memory; // 排程與安全鎖都只在本次上電有效
Esp32SensorSource sensors(monoMs);
HardwareAdapter* inputs=nullptr;
DemoHardware* hardware=nullptr;
Esp32RelayOutput* output25=nullptr;
Runtime<MemoryStore>* app=nullptr;
Session<MemoryStore>* session=nullptr;
int64_t previous=-1,report=-1,manualMaxS=0;
char fieldBoot[40]{};
bool overtimeLogged=false;
void fieldSample(const Sample& s) {
    Serial.printf(",%s,%lld,",health(s.health),s.sampled_ms);
    if (s.health==Health::Valid && std::isfinite(s.value)) Serial.printf("%.2f",s.value);
}
}
void setup() {
    const Demo* demo=localDemo();
    // 任何序列、設定檢查與網路之前先把繼電器腳位設為不動作。
    static Esp32RelayOutput relay(demo && demo->relayActiveLow);
    const bool off=demo && relay.beginOff();
    Serial.begin(115200);
    if (!demo) { Serial.println("NO_DEMO / OUTPUT DISABLED"); return; }
    if (!off) { Serial.println("RELAY OFF FAILED"); return; }
    const Station& cfg=demo->station;
    if (!cfg.expectedDevice || ESP.getEfuseMac()!=cfg.expectedDevice) {
        Serial.println("DEVICE CONFIG BLOCKED"); return;
    }
    if (!demo->gate.open() || !cfg.optics.ambient_independent) {
        Serial.println("DEMO GATE BLOCKED"); return;
    }
    if (!cfg.profile || !cfg.inputsVerified || cfg.sensors.adc_max!=4095 ||
        cfg.sensors.ambient_direction!=LightDirection::BrighterLower ||
        cfg.sensors.adc_max_age_ms<=0 || cfg.sensors.dht_max_age_ms<=0 ||
        cfg.timing.dht_period_ms<2500 || cfg.timing.adc_period_ms<=0) {
        Serial.println("INPUT CONFIG BLOCKED"); return;
    }
    static Esp32OledOutput display;
    static LampDriver lamp(relay,monoMs,cfg.optics);
    if (!lamp.begin(true)) { Serial.println("RELAY DISABLED"); return; }
    static HardwareAdapter acq(sensors,cfg.sensors,cfg.timing,lamp,display);
    static DemoHardware output(acq,demo->gate,cfg.optics);
    if (cfg.oledVerified && !display.begin(true)) Serial.println("OLED UNAVAILABLE");
    // 記憶體安全鎖不跨重置，因此以重置原因補上。須在建立 Runtime 前寫入，才會還原為鎖定並發出燈具事件。
    const auto reset=esp_reset_reason();
    memory.guard.locked=!cleanStart(int(reset));
    if (memory.guard.locked) Serial.println("ABNORMAL RESET / LOCKED");
    static Runtime<MemoryStore> runtime(output,memory,cfg.lab.clock,cfg.night,cfg.policy,cfg.feedback);
    if (!runtime.begin() || !sensors.begin(true)) { Serial.println("START BLOCKED"); return; }
    static Lab lab=cfg.lab;
    snprintf(fieldBoot,sizeof fieldBoot,"dev-%08lx%08lx%08lx%08lx",(unsigned long)esp_random(),
        (unsigned long)esp_random(),(unsigned long)esp_random(),(unsigned long)esp_random());
    lab.identity.deviceBoot=fieldBoot;
    static Session<MemoryStore> engine(runtime,lab.identity,cfg.soil);
    engine.manual={demo->manualOn && demo->manualMaxS>0,0,true};
    manualMaxS=demo->manualMaxS;
    Serial.printf("boot=%s reset=%d SUPERVISED_DEMO lock=RAM manual_on=%d manual_max=%lld\n",
        fieldBoot,int(reset),engine.manual.allowOn,manualMaxS);
    if (!network.begin(lab,engine.will())) Serial.println("NETWORK_DISABLED");
    inputs=&acq; hardware=&output; output25=&relay; app=&runtime; session=&engine;
    // 主迴圈停止超過 SDK 設定的 5 秒即重置，GPIO25 回到高阻，由外部電阻關燈。
    enableLoopWDT();
}
void loop() {
    if (!session) { delay(100); return; }
    const auto start=monoMs();
    if (!inputs->refresh()) app->inhibit();
    const auto ms=monoMs();
    if (hardware->overtime(ms)) {
        app->inhibit();
        if (!overtimeLogged) Serial.println("MAX_ON_REACHED / LOCKED");
        overtimeLogged=true;
    }
    if (previous>=0 && ms-previous<100) { delay(1); return; }
    previous=ms;
    const auto sync=network.poll(ms);
    session->manual.limitS=hardware->manualSeconds(ms,manualMaxS);
    network.receive([&](const Incoming* in) {
        session->tick(ms,sync,network.ready(),in,[](Kind k,const std::string& body) {
            if (k==Kind::Event) Serial.printf("EVENT %s\n",body.c_str()); // 送出時同步留在序列紀錄
            return network.send(k,body);
        });
    });
    if (app->timeRejected()) {
        Serial.println("TIME REJECTED / RESYNC");
        network.resync();
    }
    if (hardware->litWhileLocked(ms,app->blocked()) && !output25->released()) {
        output25->release();
        Serial.println("LIT WHILE LOCKED / GPIO25 RELEASED");
    }
    if (report<0 || ms-report>=1000) {
        report=ms;
        const auto& r=inputs->raw();
        // 與第六批錄製工具同格式，展示時也能用 field_recorder 留存。
        Serial.printf("FIELD,measured,esp01,%s,%lld,%lld,%d,%d,%d,%s,%s,%s",
            fieldBoot,ms,app->time(),associated(),network.ready(),app->blocked(),
            app->requested()?"ON":"OFF",light(app->frame().feedback),health(app->state().effective));
        fieldSample(r.ambient); fieldSample(r.lamp); fieldSample(r.soil);
        fieldSample(r.temperature); fieldSample(r.humidity);
        Serial.println();
        Serial.printf("DEMO strategy=%s source=%s schedule=%lld heap=%u min=%u stack=%u cycle=%lld\n",
            app->decision().strategy,app->decision().normal_source,app->version(),
            ESP.getFreeHeap(),ESP.getMinFreeHeap(),unsigned(uxTaskGetStackHighWaterMark(nullptr)),monoMs()-start);
    }
}
