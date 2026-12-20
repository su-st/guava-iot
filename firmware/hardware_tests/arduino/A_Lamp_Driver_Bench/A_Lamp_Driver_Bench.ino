// 僅供已驗證 3.3 V 共陽極 RGB + 330 ohm 桌面替代電路。
// 不操作繼電器或 WS2812。正式啟動閘不得解除。
#include <Arduino.h>
#include <DHT.h>
#include "esp32_sensor_source.hpp"
#include "esp32_rgb_bench_output.hpp"

using namespace guava;

int64_t benchClockMs() {
    static uint32_t previous = 0;
    static uint64_t epoch = 0;
    const uint32_t current = millis();
    if (current < previous) epoch += (uint64_t{1} << 32);
    previous = current;
    return static_cast<int64_t>(epoch + current);
}

Esp32SensorSource source(benchClockMs);
// 桌面測試 profile，僅供依已測原始 ADC 方向檢查資料品質。
SensorAcquisition acquisition(source, {4095, LightDirection::BrighterLower, 3000, 6000}, {1000, 2500});
Esp32RgbBenchOutput output;
// 首輪只收獨立肉眼參考，不填未校正門檻。正式設定仍未核准。
const OpticalProfile benchOpticalProfile{};
LampDriver driver(output, benchClockMs, benchOpticalProfile);

bool ready = false, target = false, accepted = false;
uint64_t action_id = 0;
int64_t last_report = -1, command_ms = -1, observed_ms = -1;
const char* observed = "Unmarked";

const char* feedbackText(guava::Feedback f) {
    switch (f) {
        case Feedback::On: return "On";
        case Feedback::Off: return "Off";
        case Feedback::Pending: return "Pending";
        default: return "Unknown";
    }
}
const char* healthText(guava::Health h) {
    switch (h) {
        case Health::Valid: return "Valid";
        case Health::Suspect: return "Suspect";
        case Health::Missing: return "Missing";
        case Health::Stale: return "Stale";
        case Health::Invalid: return "Invalid";
        case Health::Recovering: return "Recovering";
    }
    return "Unknown";
}
void command(bool on) {
    target = on;
    ++action_id;
    command_ms = benchClockMs();
    accepted = driver.requestLamp(target, action_id);
    observed = "Unmarked";
    observed_ms = -1;
    Serial.printf("REQUEST id=%llu target=%s accepted=%d command_ms=%lld\n",
                  (unsigned long long)action_id, target ? "ON" : "OFF", accepted,
                  (long long)command_ms);
}
void setup() {
    Serial.begin(115200);
    // 先要求低壓替代輸出 OFF，才開始採集。未採樣不能確認已熄滅。
    if (!driver.begin(true) || !source.begin(true)) {
        Serial.println("BENCH INIT BLOCKED");
        return;
    }
    ready = true;
    command(false);
    Serial.println("1=ON 0=OFF b=observed bright d=observed dark ?=uncertain r=repeat ID x=conflict ID");
}
void loop() {
    if (!ready) return;
    while (Serial.available()) {
        const char c = Serial.read();
        if (c == '1' || c == '0') command(c == '1');
        else if (c == 'b' || c == 'd' || c == '?') {
            observed = c == 'b' ? "Bright" : c == 'd' ? "Dark" : "Uncertain";
            observed_ms = benchClockMs();
        } else if (c == 'r' || c == 'x') {
            const bool reply = driver.requestLamp(c == 'r' ? target : !target, action_id);
            Serial.printf("ID_CHECK id=%llu same=%d accepted=%d\n",
                          (unsigned long long)action_id, c == 'r', reply);
        }
    }
    if (!acquisition.refresh()) {
        command(false);
        ready = false;
        Serial.println("ACQUISITION BLOCKED; OFF REQUESTED");
        return;
    }
    const auto now = benchClockMs();
    auto frame = acquisition.poll(now);
    const auto& raw = acquisition.raw();
    frame.feedback = driver.tick(now, raw, frame);
    if (last_report >= 0 && now - last_report < 1000) return;
    last_report = now;
    Serial.printf("mono_ms=%lld | command=%s id=%llu accepted=%d cmd_ms=%lld | Ambient raw=%.0f ms=%lld health=%s | Lamp raw=%.0f ms=%lld health=%s | Feedback=%s | observed=%s observed_ms=%lld\n",
                  (long long)now, target ? "ON" : "OFF", (unsigned long long)action_id,
                  accepted, (long long)command_ms,
                  raw.ambient.value, (long long)raw.ambient.sampled_ms, healthText(frame.ambient.health),
                  raw.lamp.value, (long long)raw.lamp.sampled_ms, healthText(frame.lamp.health),
                  feedbackText(frame.feedback), observed, (long long)observed_ms);
}
