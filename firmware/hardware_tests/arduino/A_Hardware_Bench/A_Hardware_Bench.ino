// 獨立低壓桌面原型；原有 RGB 替代接線，禁止接繼電器、WS2812 或市電。
// 不接 Wi-Fi、MQTT、正式控制；不更改 D 的主程式與安全閘。
#include <Arduino.h>
#include "src/drivers/esp32_sensor_source.hpp"
#include "src/drivers/esp32_rgb_bench_output.hpp"
#include "src/drivers/hardware_adapter.hpp"
#include "src/display/esp32_oled_output.hpp"

using namespace guava;

int64_t benchClockMs() {
    static uint32_t previous = 0;
    static uint64_t epoch = 0;
    const uint32_t current = millis();
    if (current < previous) epoch += uint64_t{1} << 32;
    previous = current;
    return static_cast<int64_t>(epoch + current);
}

Esp32SensorSource source(benchClockMs);
Esp32RgbBenchOutput output;
// 未核定正式光學區間，故預設 Unknown；第三階段正反例保留。
const OpticalProfile benchOpticalProfile{};
LampDriver lamp(output, benchClockMs, benchOpticalProfile);
Esp32OledOutput oled;
HardwareAdapter driver(source, {4095, LightDirection::RawForCore, 3000, 6000},
                       {1000, 2500}, lamp, oled);
Hardware& hw = driver;
bool ready = false, target = false;
uint64_t action_id = 0;
int64_t last_report = -1;
const char* reason = "BENCH";

void command(bool on) {
    const bool accepted = hw.requestLamp(on, ++action_id);
    if (accepted) target = on;
    reason = accepted ? "BENCH REQUEST" : "REQUEST FAILED";
    Serial.printf("REQUEST id=%llu target=%s accepted=%d\n",
                  (unsigned long long)action_id, on ? "ON" : "OFF", accepted);
}

void setup() {
    Serial.begin(115200);
    if (!lamp.begin(true) || !source.begin(true)) {
        Serial.println("BENCH INIT BLOCKED");
        return;
    }
    const bool oled_ok = oled.begin(true);
    Serial.printf("OLED ready=%d address=0x%02X\n", oled_ok, (unsigned)oled.address());
    ready = true;
    command(false);
    Serial.println("1=ON 0=OFF | OLED CMD/FB independent | raw ADC");
}

void loop() {
    if (!ready) return;
    while (Serial.available()) {
        const char c = Serial.read();
        if (c == '0' || c == '1') command(c == '1');
    }
    if (!driver.refresh()) {
        command(false);
        ready = false;
        Serial.println("ACQUISITION BLOCKED; OFF REQUESTED");
        return;
    }
    const auto now = benchClockMs();
    const auto frame = hw.poll(now);
    if (last_report >= 0 && now - last_report < 1000) return;
    last_report = now;
    // 未校時，不能把單調時鐘當作 NTP 時間品質。
    hw.render({frame, false, target, reason});
    const auto& raw = driver.raw();
    Serial.printf("mono_ms=%lld | CMD=%s FB=%s | AMB raw=%.0f value=%.0f %s | LAMP raw=%.0f %s | SOIL raw=%.0f %s | TEMP=%.1f %s HUM=%.1f %s | OLED=%d\n",
                  (long long)now, target ? "ON" : "OFF", oledFeedback(frame.feedback),
                  raw.ambient.value, frame.ambient.value, oledHealth(frame.ambient.health),
                  raw.lamp.value, oledHealth(frame.lamp.health), raw.soil.value, oledHealth(frame.soil.health),
                  frame.temperature.value, oledHealth(frame.temperature.health),
                  frame.humidity.value, oledHealth(frame.humidity.health), oled.ready());
}
