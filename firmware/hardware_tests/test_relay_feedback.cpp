// 繼電器輸出順序與「燈旁遮罩」回饋的桌面檢查。數值皆為合成，不是實板門檻。
#include "esp32_relay_output.hpp"
#include <iostream>
#include <stdexcept>
using namespace guava;
static int checks = 0;
static int64_t clock_ms = 0;
static void check(bool ok, const char* what) { ++checks; if (!ok) throw std::runtime_error(what); }

static void relay(bool active_low) {
    auto& calls = lamp_stub::calls;
    calls.clear();
    const int off = active_low ? HIGH : LOW, on = active_low ? LOW : HIGH;
    Esp32RelayOutput output(active_low);
    check(calls.empty() && !output.write(true) && calls.empty(), "constructor and pre-init touch nothing");
    check(output.beginOff() && calls.size() == 3 && calls[0].kind == 'W' && calls[0].value == off &&
          calls[1].kind == 'M' && calls[1].value == OUTPUT && calls[2].value == off, "OFF latched before output");
    check(output.beginOff() && calls.size() == 3, "begin is idempotent");
    check(output.write(true) && calls.back().value == on, "ON level");
    check(output.write(false) && calls.back().value == off, "OFF level");
    output.release();
    check(output.released() && calls.back().kind == 'M' && calls.back().value == INPUT, "released to high impedance");
    const auto n = calls.size();
    check(!output.write(true) && output.write(false) && !output.beginOff() && calls.size() == n, "never drives again");
    output.release();
    check(calls.size() == n, "release is idempotent");
    for (const auto& c : calls) check(c.pin == 25, "only GPIO25");
}
static OpticalProfile shielded() {
    OpticalProfile p{};
    p.approved = p.ambient_independent = true;
    p.adc_max = 4095; p.disconnected_max = 500;
    p.on_min = 800; p.on_max = 1600; p.off_min = 2400; p.off_max = 3900;
    p.settle_ms = 100; p.max_age_ms = 1500; p.max_pair_skew_ms = 0; p.max_gap_ms = 1500;
    p.required_samples = 2;
    return p;
}
static Feedback observe(LampOptical& o, Sample ambient, float lamp, Health health = Health::Valid) {
    RawSensorFrame raw;
    raw.ambient = ambient;
    raw.lamp = {lamp, health, clock_ms};
    SensorSampler sampler({4095, LightDirection::RawForCore, 1500, 6000});
    sampler.update(raw);
    return o.observe(clock_ms, raw, sampler.poll(clock_ms));
}
int main() {
    try {
        relay(false);
        relay(true);
        LampOptical o(shielded());
        o.afterCommand(0);
        const Sample missing = noSensorSample();
        clock_ms = 200;
        check(observe(o, missing, 3000) == Feedback::Pending, "first dark sample");
        clock_ms = 400;
        check(observe(o, missing, 3000) == Feedback::Off, "OFF confirmed without ambient");
        check(observe(o, missing, 3000) == Feedback::Off, "same sample keeps result");
        check(observe(o, missing, 1000) == Feedback::Unknown, "same stamp changed value");
        o.afterCommand(400);
        clock_ms = 600;
        observe(o, {0, Health::Valid, 600}, 1000);
        clock_ms = 800;
        check(observe(o, {0, Health::Valid, 800}, 1000) == Feedback::On, "ON confirmed, ambient unplugged");
        clock_ms = 1000;
        check(observe(o, missing, 300) == Feedback::Unknown, "lamp sensor unplugged never means ON");
        clock_ms = 1200;
        check(observe(o, missing, 0) == Feedback::Unknown, "lamp pulled down to zero");
        clock_ms = 1400;
        check(observe(o, missing, 4095) == Feedback::Unknown, "lamp saturated");
        clock_ms = 1600;
        check(observe(o, missing, 2000) == Feedback::Unknown, "between bands");
        clock_ms = 1800;
        check(observe(o, missing, 1000, Health::Missing) == Feedback::Unknown, "lamp missing");
        auto bad = shielded(); bad.disconnected_max = -1;
        check(!LampOptical(bad).profileValid(), "disconnect level required");
        bad = shielded(); bad.on_min = 400;
        check(!LampOptical(bad).profileValid(), "ON band overlaps disconnected lamp");
        bad = shielded(); bad.on_max = 2500;
        check(!LampOptical(bad).profileValid(), "overlapping bands");
        bad = shielded(); bad.ambient_independent = false;
        check(!LampOptical(bad).profileValid(), "default mode still needs ambient band");
        std::cout << checks << " relay and shielded feedback checks OK\n";
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << "\n";
        return 1;
    }
}
