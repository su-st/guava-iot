#include "esp32_sensor_source.hpp"
#include <iostream>
#include <stdexcept>

using namespace guava;
static int checks = 0;
static int64_t fake_clock = 100;
static int64_t clockMs() { return fake_clock++; }
static void check(bool ok, const char* name) {
    ++checks;
    if (!ok) throw std::runtime_error(name);
}
int main() {
    try {
        Esp32SensorSource source(clockMs);
        check(!source.begin() && stub_arduino::adc_bits == 0 &&
              stub_dht::begins == 0, "default no init");
        check(source.readAdc(AdcChannel::Ambient).health == Health::Missing &&
              stub_arduino::adc_calls == 0, "disabled ADC no IO");
        check(source.readDht().humidity.health == Health::Missing &&
              stub_dht::hum_calls == 0, "disabled DHT no IO");
        Esp32SensorSource no_clock(nullptr);
        check(!no_clock.begin(true), "missing clock blocks init");
        fake_clock = -1;
        check(!source.begin(true), "invalid clock blocks init");
        fake_clock = 100;
        check(source.begin(true) && stub_arduino::adc_bits == 12 &&
              stub_dht::pin == 27 && stub_dht::type == DHT11, "explicit prototype setup");
        check(source.begin(true) && stub_dht::begins == 1, "idempotent begin");
        auto ambient = source.readAdc(AdcChannel::Ambient);
        check(ambient.health == Health::Valid && ambient.value == 2000 &&
              stub_arduino::last_pin == 34, "environment pin");
        auto lamp = source.readAdc(AdcChannel::Lamp);
        check(lamp.value == 2000 && stub_arduino::last_pin == 33 &&
              lamp.sampled_ms > ambient.sampled_ms, "lamp pin and stamp");
        stub_arduino::adc_value = 4095;
        auto soil = source.readAdc(AdcChannel::Soil);
        check(soil.value == 4095 && stub_arduino::last_pin == 32, "raw soil pin");
        check(source.readAdc(static_cast<AdcChannel>(99)).health == Health::Missing &&
              stub_arduino::adc_calls == 3, "invalid channel no IO");
        auto dht = source.readDht();
        check(dht.temperature.value == 26 && dht.humidity.value == 50 &&
              dht.temperature.sampled_ms == dht.humidity.sampled_ms &&
              dht.temperature.sampled_ms > soil.sampled_ms, "DHT pair");
        stub_dht::temperature = NAN;
        dht = source.readDht();
        check(dht.temperature.health == Health::Missing && std::isnan(dht.temperature.value) &&
              dht.humidity.health == Health::Valid, "one DHT channel failed");
        stub_dht::humidity = NAN;
        dht = source.readDht();
        check(dht.humidity.health == Health::Missing && dht.temperature.health == Health::Missing, "both failed");
        check(stub_dht::temp_calls == 3 && stub_dht::hum_calls == 3, "actual invocation count");
        stub_dht::temperature = 26.3f;
        stub_dht::humidity = 50;
        // 整合測試使用 stub 而非 Arduino SDK；此處 profile 只用於測試。
        SensorAcquisition acquisition(source, {4095, LightDirection::BrighterLower, 3000, 6000}, {1000, 2500});
        stub_arduino::adc_value = 3000;
        check(acquisition.refresh(), "source-to-sampler bridge");
        auto f = acquisition.poll(source.nowMs());
        check(f.ambient.value == 1095 && acquisition.raw().ambient.value == 3000 &&
              f.temperature.health == Health::Valid &&
              f.feedback == Feedback::Unknown, "bridge snapshot");
        std::cout << checks << " ESP32 sensor source stub checks OK\n";
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << "\n";
        return 1;
    }
}
