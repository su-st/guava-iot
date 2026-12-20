#include "sensor_sampler.hpp"
#include "mock.hpp"
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace guava;

static int checks = 0;
static void check(bool ok, const char* name) {
    ++checks;
    if (!ok) throw std::runtime_error(name);
}

int main() {
    try {
        // 全部是合成樣本與測試專用參數，不代表已核准的板端 policy。
        const SensorProfile profile{4095, LightDirection::BrighterLower, 3000, 6000};
        SensorSampler sampler(profile);
        auto frame = sampler.poll(1000);
        check(frame.ambient.health == Health::Missing && std::isnan(frame.ambient.value), "initial missing");
        check(frame.feedback == Feedback::Unknown, "no optical evidence");

        RawSensorFrame raw;
        raw.ambient = {3000, Health::Valid, 1000};
        raw.lamp = {2500, Health::Valid, 1001};
        raw.soil = {2000, Health::Valid, 1002};
        raw.temperature = {29, Health::Valid, 900};
        raw.humidity = {70, Health::Valid, 900};
        sampler.update(raw);
        frame = sampler.poll(1002);
        check(frame.ambient.health == Health::Valid && frame.ambient.value == 1095, "ambient direction");
        check(frame.lamp.value == 2500 && frame.soil.value == 2000, "lamp and soil raw");
        check(frame.temperature.value == 29 && frame.humidity.value == 70, "DHT channels");
        check(frame.ambient.sampled_ms == 1000 && frame.lamp.sampled_ms == 1001 &&
              frame.soil.sampled_ms == 1002 && frame.temperature.sampled_ms == 900, "independent timestamps");
        check(sampler.raw().ambient.value == 3000, "raw retained");
        check(sampler.poll(2000).ambient.value == 1095 &&
              sampler.poll(2000).ambient.sampled_ms == 1000, "no double conversion or fake refresh");
        check(sampler.poll(4000).ambient.health == Health::Valid, "age boundary");
        check(sampler.poll(4001).ambient.health == Health::Stale &&
              sampler.poll(4001).lamp.health == Health::Valid, "independent stale");
        check(sampler.poll(6901).temperature.health == Health::Stale, "DHT stale");

        SensorSampler unconfirmed;
        unconfirmed.update(raw);
        check(unconfirmed.poll(1002).ambient.health == Health::Suspect &&
              unconfirmed.poll(1002).ambient.value == 3000, "unconfirmed mapping blocked");
        SensorSampler rising({4095, LightDirection::BrighterHigher, 3000, 6000});
        rising.update(raw);
        check(rising.poll(1002).ambient.value == 3000, "explicit brighter higher");
        SensorSampler unknown({4095, LightDirection::Unconfirmed, 3000, 6000});
        unknown.update(raw);
        check(unknown.poll(1002).ambient.health == Health::Suspect, "unknown direction not valid");

        raw.ambient = {4095, Health::Valid, 2000};
        raw.lamp = {0, Health::Valid, 2000};
        sampler.update(raw);
        frame = sampler.poll(2000);
        check(frame.ambient.health == Health::Suspect && sampler.raw().ambient.value == 4095, "dark saturation");
        check(frame.lamp.health == Health::Suspect && frame.lamp.value == 0, "zero retained");
        raw.ambient = {4100, Health::Valid, 2000};
        raw.lamp = {10.5f, Health::Valid, 2000};
        sampler.update(raw);
        check(sampler.poll(2000).ambient.health == Health::Invalid &&
              sampler.poll(2000).lamp.health == Health::Invalid, "impossible ADC");

        raw.ambient = {3000, Health::Missing, 2000}; // 例如已知斷線，ADC 仍讀到數字
        raw.lamp = {2500, Health::Valid, 2000};
        sampler.update(raw);
        frame = sampler.poll(2000);
        check(frame.ambient.health == Health::Missing && std::isnan(frame.ambient.value), "missing must not be zero");
        check(sampler.raw().ambient.value == 3000 && frame.lamp.health == Health::Valid, "known disconnection raw retained");
        raw.ambient = {3000, Health::Invalid, 2000};
        raw.temperature = {std::numeric_limits<float>::quiet_NaN(), Health::Valid, 2000};
        raw.humidity = {101, Health::Valid, 2000};
        sampler.update(raw);
        frame = sampler.poll(2000);
        check(frame.ambient.health == Health::Invalid && frame.lamp.health == Health::Valid, "explicit diagnostic failure independent");
        check(frame.temperature.health == Health::Invalid && frame.humidity.health == Health::Invalid, "DHT invalid");
        check(frame.soil.health == Health::Valid, "DHT failure does not disable soil");

        raw.lamp = {2500, Health::Valid, 3000};
        raw.ambient = {3000, Health::Valid, -1};
        sampler.update(raw);
        check(sampler.poll(2000).lamp.health == Health::Invalid, "future timestamp");
        check(sampler.poll(2000).ambient.health == Health::Invalid, "negative timestamp");
        raw.lamp = {2500, Health::Recovering, 2000};
        sampler.update(raw);
        check(sampler.poll(2000).lamp.health == Health::Recovering, "do not promote recovering");

        // 直接交給既有假驅動驗證契約相容；不改 D 原本 runner。
        Mock mock;
        mock.injected = sampler.poll(2000);
        check(mock.poll(2000).lamp.health == Health::Recovering, "SampleFrame contract handoff");
        check(mock.requestLamp(true, 1) && mock.tick(2000) == Feedback::Unknown, "command is not optical feedback");
        check(mock.requestLamp(true, 1) && mock.calls == 1, "duplicate command no output");
        check(!mock.requestLamp(false, 1) && mock.calls == 1, "conflicting action id rejected");
        mock.injected.feedback = Feedback::On; // 手動注入光學觀測，而非從 requested 複製
        check(mock.requestLamp(false, 2) && mock.tick(2000) == Feedback::On, "off can still observe light");

        std::cout << checks << " sensor sampler checks OK\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << '\n';
        return 1;
    }
}
