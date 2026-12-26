#include "sensor_acquisition.hpp"
#include <cmath>
#include <iostream>
#include <stdexcept>

using namespace guava;
static int checks = 0;
static void check(bool ok, const char* name) {
    ++checks;
    if (!ok) throw std::runtime_error(name);
}

struct FakeSource final : SensorSource {
    int64_t clock = 0;
    unsigned adc_calls = 0, dht_calls = 0;
    bool missing_ambient = false, missing_dht = false;
    bool rewind_on_adc = false;
    int64_t nowMs() override { return clock; }
    Sample readAdc(AdcChannel channel) override {
        ++adc_calls;
        const auto stamp = ++clock;
        if (rewind_on_adc) clock -= 10;
        switch (channel) {
            case AdcChannel::Ambient:
                return {3000, missing_ambient ? Health::Missing : Health::Valid, stamp};
            case AdcChannel::Lamp: return {2500, Health::Valid, stamp};
            case AdcChannel::Soil: return {4095, Health::Valid, stamp};
        }
        return noSensorSample();
    }
    DhtSamples readDht() override {
        ++dht_calls;
        const auto stamp = ++clock;
        if (missing_dht)
            return {{NAN, Health::Missing, stamp}, {NAN, Health::Missing, stamp}};
        return {{26, Health::Valid, stamp}, {50, Health::Valid, stamp}};
    }
};

int main() {
    try {
        // 合成測試專用參數，並非正式核准 policy。
        const SensorProfile profile{4095, LightDirection::BrighterLower, 3000, 6000};
        FakeSource src;
        SensorAcquisition acq(src, profile, {1000, 2500});
        check(acq.poll(0).ambient.health == Health::Missing, "before first capture");
        check(src.adc_calls == 0 && src.dht_calls == 0, "poll never reads");
        check(acq.refresh(), "first refresh");
        check(src.adc_calls == 3 && src.dht_calls == 1, "one capture per channel");
        auto f = acq.poll(src.clock);
        check(f.ambient.value == 1095 && acq.raw().ambient.value == 3000, "raw/normalized");
        check(f.lamp.value == 2500 && f.soil.value == 4095, "lamp and soil retained");
        check(f.soil.health == Health::Suspect, "soil saturation");
        check(f.temperature.value == 26 && f.humidity.value == 50, "DHT pair");
        check(f.ambient.sampled_ms == 1 && f.lamp.sampled_ms == 2 &&
              f.soil.sampled_ms == 3 && f.temperature.sampled_ms == 4 &&
              f.humidity.sampled_ms == 4, "actual independent stamps");
        check(f.feedback == Feedback::Unknown, "no fabricated feedback");
        src.clock = 1002;
        check(acq.refresh() && src.adc_calls == 3 && src.dht_calls == 1, "not due");
        src.clock = 1003;
        check(acq.refresh() && src.adc_calls == 6 && src.dht_calls == 1, "ADC due only");
        f = acq.poll(src.clock);
        check(f.temperature.sampled_ms == 4 && f.ambient.sampled_ms == 1004, "DHT not retimestamped");
        src.clock = 2504;
        src.missing_dht = true;
        check(acq.refresh() && src.dht_calls == 2 && src.adc_calls == 9, "two groups due");
        f = acq.poll(src.clock);
        check(f.temperature.health == Health::Missing && std::isnan(f.temperature.value), "DHT failure no old value");
        check(f.humidity.health == Health::Missing && f.lamp.health == Health::Valid, "independent DHT failure");
        src.clock = 3507;
        src.missing_ambient = true;
        check(acq.refresh(), "known disconnect capture");
        f = acq.poll(src.clock);
        check(f.ambient.health == Health::Missing && std::isnan(f.ambient.value), "known disconnect not valid");
        check(acq.raw().ambient.value == 3000 && f.lamp.health == Health::Valid, "diagnostic raw preserved");
        src.clock = 9000;
        src.missing_ambient = false;
        src.missing_dht = false;
        check(acq.refresh() && src.adc_calls == 15 && src.dht_calls == 3, "no catch-up burst");
        f = acq.poll(src.clock);
        check(f.ambient.health == Health::Valid && f.temperature.health == Health::Valid, "new measured values");
        check(acq.poll(15010).ambient.health == Health::Stale &&
              acq.poll(15010).temperature.health == Health::Stale, "stale without refresh");
        check(src.adc_calls == 15 && src.dht_calls == 3, "stale query no reads");
        src.clock = 8999;
        check(!acq.refresh() && acq.clockFault(), "clock rollback latch");
        check(acq.poll(8999).ambient.health == Health::Missing &&
              acq.poll(8999).temperature.health == Health::Missing, "rollback clears stale snapshot");
        src.clock = 20000;
        check(!acq.refresh() && src.adc_calls == 15, "fault not self-cleared");
        FakeSource disabled;
        SensorAcquisition off(disabled);
        check(off.refresh() && disabled.adc_calls == 0 && disabled.dht_calls == 0, "default sampling disabled");
        SensorAcquisition invalid(disabled, profile, {1000, 1000});
        check(!invalid.timingValid() && !invalid.refresh() && disabled.adc_calls == 0, "too-fast DHT rejected");
        SensorAcquisition badadc(disabled, profile, {-1, 2500});
        check(!badadc.refresh() && disabled.dht_calls == 0, "negative interval rejected");
        FakeSource onlyadc;
        SensorAcquisition adc(onlyadc, profile, {1000, 0});
        check(adc.refresh() && onlyadc.adc_calls == 3 && onlyadc.dht_calls == 0, "ADC independently enabled");
        FakeSource onlydht;
        SensorAcquisition dht(onlydht, profile, {0, 2500});
        check(dht.refresh() && onlydht.adc_calls == 0 && onlydht.dht_calls == 1, "DHT independently enabled");
        FakeSource during;
        during.clock = 20;
        during.rewind_on_adc = true;
        SensorAcquisition rewind(during, profile, {1000, 2500});
        check(!rewind.refresh() && rewind.clockFault() && during.dht_calls == 0, "rollback during read blocks further group");
        check(rewind.poll(20).lamp.health == Health::Missing, "no partial snapshot after rollback");
        std::cout << checks << " sensor acquisition checks OK\n";
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << "\n";
        return 1;
    }
}
