#if !defined(GUAVA_MEASURED) || defined(GUAVA_MOCK_ONLY) || defined(GUAVA_WS2812) || defined(GUAVA_RELAY)
#error "Only input or low-voltage RGB bench is allowed"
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
#ifdef GUAVA_RGB_BENCH
#include <esp32_rgb_bench_output.hpp>
#endif
#include "station.hpp"
#include "src/board/guard_image.hpp"
SET_LOOP_TASK_STACK_SIZE(16384)
using namespace guava;
using namespace guava::board;
#ifdef GUAVA_LOCAL_STATION
#include <private_station.hpp>
#else
const Station* localStation() __attribute__((weak));
#endif
namespace {
int64_t monoMs() { return esp_timer_get_time()/1000; }
Network network;
MemoryStore cache; // 僅同次開機排程，安全紀錄走獨立 NVS
Esp32SensorSource sensors(monoMs);
HardwareAdapter* inputs=nullptr;
Runtime<MemoryStore>* app=nullptr;
Session<MemoryStore>* session=nullptr;
int64_t previous=-1,report=-1;
#ifndef GUAVA_RGB_BENCH
char fieldBoot[40]{};
void fieldSample(const Sample& s) {
    Serial.printf(",%s,%lld,",health(s.health),s.sampled_ms);
    if(s.health==Health::Valid && std::isfinite(s.value)) Serial.printf("%.2f",s.value);
}
#endif
}
void setup() {
    Serial.begin(115200);
    #ifdef GUAVA_LOCAL_STATION
    const Station* cfg=localStation();
#else
    const Station* cfg=localStation ? localStation() : nullptr;
#endif
    if (!cfg) { Serial.println("NO_STATION / OUTPUT DISABLED"); return; }
#ifdef GUAVA_LOCAL_STATION
#if defined(GUAVA_RGB_BENCH)
#error "Private bench config is read-only"
#endif
    if (!cfg->expectedDevice || ESP.getEfuseMac()!=cfg->expectedDevice || cfg->rgbOffVerified) {
        Serial.println("DEVICE CONFIG BLOCKED"); return;
    }
#endif
    static Esp32OledOutput display;
#ifdef GUAVA_RGB_BENCH
    static Esp32RgbBenchOutput output;
    static LampDriver lamp(output,monoMs,cfg->optics);
    if (!lamp.begin(cfg->rgbOffVerified)) { Serial.println("RGB DISABLED"); return; }
    constexpr bool attached=true;
    static NvsBackend disk("guava-rgb");
#else
    struct Disabled final : LampOutput {
        bool beginOff() override { return false; }
        bool write(bool) override { return false; }
    };
    static Disabled output;
    static LampDriver lamp(output,monoMs);
    constexpr bool attached=false;
    static NvsBackend disk("guava-read");
#endif
    static HardwareAdapter acq(sensors,cfg->sensors,cfg->timing,lamp,display);
    static BenchHardware hardware(acq,attached);
    if (!cfg->profile || !cfg->inputsVerified || cfg->sensors.adc_max!=4095 ||
        cfg->sensors.ambient_direction!=LightDirection::BrighterLower ||
        cfg->sensors.adc_max_age_ms<=0 || cfg->sensors.dht_max_age_ms<=0 ||
        cfg->timing.dht_period_ms<2500 || cfg->timing.adc_period_ms<=0 || cfg->timing.dht_period_ms<=0) {
        Serial.println("INPUT CONFIG BLOCKED"); return;
    }
    if (cfg->oledVerified && !display.begin(true)) Serial.println("OLED UNAVAILABLE");
    static NvsGuard guard(disk,binding(ESP.getEfuseMac(),cfg->profile,attached));
    GuardRecord initial{};
    if (!guard.loadGuard(initial)) Serial.println("GUARD_UNINITIALIZED_OR_INVALID");
    if (!attached) Serial.println("READ_ONLY / NO_ACTUATOR");
    static Runtime<MemoryStore> runtime(hardware,cache,cfg->lab.clock,cfg->night,cfg->policy,cfg->feedback,guard);
    if (!runtime.begin() || !sensors.begin(true)) { Serial.println("START BLOCKED"); return; }
    static Lab lab=cfg->lab;
    char boot[40]{};
    snprintf(boot,sizeof boot,"dev-%08lx%08lx%08lx%08lx",(unsigned long)esp_random(),
        (unsigned long)esp_random(),(unsigned long)esp_random(),(unsigned long)esp_random());
    lab.identity.deviceBoot=boot;
#ifndef GUAVA_RGB_BENCH
    snprintf(fieldBoot,sizeof fieldBoot,"%s",boot);
#endif
    static Session<MemoryStore> engine(runtime,lab.identity,cfg->soil);
    Serial.printf("boot=%s guard=%s OUTPUT_ON_DISABLED\n",boot,runtime.blocked()?"LOCKED":"OK");
    if (!network.begin(lab,engine.will())) Serial.println("NETWORK_DISABLED");
    inputs=&acq; app=&runtime; session=&engine;
}
void loop() {
    if (!session) { delay(100); return; }
    const auto start=monoMs();
    if (!inputs->refresh()) app->inhibit();
    const auto ms=monoMs();
    if (previous>=0 && ms-previous<100) { delay(1); return; }
    previous=ms;
    const auto sync=network.poll(ms);
    network.receive([&](const Incoming* in) {
        session->tick(ms,sync,network.ready(),in,[](Kind k,const std::string& body) {
            return network.send(k,body);
        });
    });
    if (report<0 || ms-report>=1000) {
        report=ms;
        const auto& r=inputs->raw();
#ifndef GUAVA_RGB_BENCH
        // 本機採樣證據獨立於 MQTT。原始健康狀態與決策端有效性分列。
        Serial.printf("FIELD,measured,esp01,%s,%lld,%lld,%d,%d,%d,%s,%s,%s",
            fieldBoot,ms,app->time(),associated(),network.ready(),app->blocked(),
            app->requested()?"ON":"OFF",light(app->frame().feedback),health(app->state().effective));
        fieldSample(r.ambient); fieldSample(r.lamp); fieldSample(r.soil);
        fieldSample(r.temperature); fieldSample(r.humidity);
        Serial.println();
#endif
        Serial.printf("ms=%lld adc=%.0f/%.0f/%.0f temp=%.1f rh=%.1f wifi=%d utc=%lld mqtt=%d lock=%d heap=%u min=%u block=%u stack=%u cycle=%lld\n",
            ms,r.ambient.value,r.lamp.value,r.soil.value,r.temperature.value,r.humidity.value,
            associated(),app->time(),network.ready(),app->blocked(),ESP.getFreeHeap(),ESP.getMinFreeHeap(),
            ESP.getMaxAllocHeap(),unsigned(uxTaskGetStackHighWaterMark(nullptr)),monoMs()-start);
    }
}
