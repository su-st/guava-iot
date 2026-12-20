// A 第二階段獨立低壓桌面採集測試；不使用正式主程式或燈具輸出。
#include <Arduino.h>
#include <DHT.h>
#include "esp32_sensor_source.hpp"

using namespace guava;

// 僅供單任務原型試驗；正式開機單調時鐘由 D 提供。
int64_t benchClockMs() {
    static uint32_t previous = 0;
    static uint64_t epoch = 0;
    const uint32_t current = millis();
    if (current < previous) epoch += (uint64_t{1} << 32);
    previous = current;
    return static_cast<int64_t>(epoch + current);
}

Esp32SensorSource source(benchClockMs);
// 桌面試驗參數：方向仍未核准，環境值保持原始方向並為 Suspect。
// 不提供任何正式亮度門檻或光學回饋判斷。
SensorAcquisition acquisition(source,
    {4095, LightDirection::Unconfirmed, 3000, 6000},
    {1000, 2500});

bool ready = false;
int64_t last_report = -1;
const char* healthText(guava::Health health) {
    switch (health) {
        case Health::Missing: return "Missing";
        case Health::Valid: return "Valid";
        case Health::Suspect: return "Suspect";
        case Health::Invalid: return "Invalid";
        case Health::Stale: return "Stale";
        case Health::Recovering: return "Recovering";
    }
    return "Unknown";
}

void printChannel(const char* name, const guava::Sample& raw, const guava::Sample& checked) {
    Serial.printf(" | %s raw=%.1f ms=%lld health=%s", name, raw.value,
                  static_cast<long long>(raw.sampled_ms), healthText(checked.health));
}

void setup() {
    Serial.begin(115200);
    ready = source.begin(true); // 僅這支獨立測試原型使用
    Serial.println(ready ? "A acquisition bench (no lamp output)" : "A acquisition init blocked");
}

void loop() {
    if (!ready) return;
    if (!acquisition.refresh()) {
        Serial.println("Acquisition blocked: invalid timing or monotonic clock");
        ready = false;
        return;
    }
    const int64_t now = benchClockMs();
    if (last_report >= 0 && now - last_report < 1000) return;
    last_report = now;
    const auto frame = acquisition.poll(now);
    const auto& raw = acquisition.raw();
    Serial.printf("mono_ms=%lld", static_cast<long long>(now));
    printChannel("Ambient", raw.ambient, frame.ambient);
    printChannel("Lamp", raw.lamp, frame.lamp);
    printChannel("Soil", raw.soil, frame.soil);
    printChannel("Temp", raw.temperature, frame.temperature);
    printChannel("Hum", raw.humidity, frame.humidity);
    Serial.println(" | Feedback=Unknown");
}
