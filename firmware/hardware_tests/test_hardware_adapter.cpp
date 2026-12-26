#include "hardware_adapter.hpp"
#include <cstring>
#include <iostream>
#include <stdexcept>

using namespace guava;
static int checks = 0;
static void check(bool ok, const char* name) {
    ++checks;
    if (!ok) throw std::runtime_error(name);
}
static int64_t stamp = 0;
static int64_t clockMs() { return stamp; }
struct FakeSource : SensorSource {
    float ambient = 2400, lamp = 2100, soil = 4095;
    Health lamp_health = Health::Valid;
    unsigned adc_reads = 0;
    int64_t nowMs() override { return stamp; }
    Sample readAdc(AdcChannel channel) override {
        ++adc_reads;
        if (channel == AdcChannel::Lamp) return {lamp, lamp_health, stamp};
        return {channel == AdcChannel::Ambient ? ambient : soil, Health::Valid, stamp};
    }
    DhtSamples readDht() override {
        return {{26.5f, Health::Valid, stamp}, {51, Health::Valid, stamp}};
    }
};
struct FakeLamp : LampOutput {
    unsigned writes = 0, boots = 0;
    bool last = false;
    bool beginOff() override { ++boots; last = false; return true; }
    bool write(bool on) override { ++writes; last = on; return true; }
};
struct FakeDisplay : DisplayOutput {
    unsigned calls = 0;
    OledFrame last{};
    void show(const OledFrame& frame) override { ++calls; last = frame; }
};

int main() {
    try {
        FakeSource source;
        FakeLamp output;
        FakeDisplay display;
        // 合成專用區間，不是現場校正。
        LampDriver lamp(output, clockMs, {true, 4095, 2000, 3000, 400, 900,
                                          1800, 2600, 100, 300, 0, 250, 2});
        HardwareAdapter adapter(source, {4095, LightDirection::BrighterLower, 300, 6000},
                                {100, 2500}, lamp, display);
        Hardware& hw = adapter;
        check(output.boots == 0 && source.adc_reads == 0 && display.calls == 0, "no implicit IO");
        check(!hw.requestLamp(true, 1), "disabled output");
        check(hw.poll(0).ambient.health == Health::Missing && hw.tick(0) == Feedback::Unknown, "missing before sample");
        check(!lamp.begin() && output.boots == 0, "gate unchanged");
        check(lamp.begin(true) && output.boots == 1 && !output.last, "boot off");
        check(adapter.refresh(), "initial refresh");
        const auto f = hw.poll(0);
        check(f.ambient.value == 2400 && f.ambient.health == Health::Valid, "D owns direction: raw ambient");
        check(f.lamp.value == 2100 && adapter.raw().lamp.value == 2100, "raw lamp");
        check(f.soil.value == 4095 && f.soil.health == Health::Suspect, "soil saturation preserved");
        check(f.temperature.value == 26.5f && f.humidity.value == 51, "DHT present");
        check(source.adc_reads == 3 && hw.poll(0).ambient.sampled_ms == 0 && source.adc_reads == 3, "poll no I/O");
        check(hw.requestLamp(true, 1) && output.last && output.writes == 1, "request forwarded");
        check(hw.requestLamp(true, 1) && output.writes == 1, "same id idempotent");
        check(!hw.requestLamp(false, 1) && output.writes == 1, "conflict rejected");
        check(hw.tick(0) == Feedback::Pending, "no command derived feedback");

        stamp = 100;
        check(adapter.refresh() && hw.poll(stamp).feedback == Feedback::Pending, "one independent observation");
        check(hw.tick(stamp) == Feedback::Pending, "same sample not counted twice");
        stamp = 200;
        check(adapter.refresh() && hw.tick(stamp) == Feedback::Off, "ON requested but actual off");
        auto view = View{hw.poll(stamp), false, true, "BLOCKED_BY_TEST"};
        hw.render(view);
        check(std::strcmp(display.last.rows[0], "GUAVA CLOCK:INVALID") == 0, "invalid wall clock shown");
        check(std::strcmp(display.last.rows[1], "CMD:ON FB:OFF") == 0, "display mismatch explicit");
        check(std::strcmp(display.last.rows[2], "AMB:2400") == 0, "display raw ambient");
        check(std::strcmp(display.last.rows[4], "SOIL:-- SUSPECT") == 0, "untrusted sample not numeric");
        check(std::strcmp(display.last.rows[5], "TEMP:26.5 C") == 0, "temperature units");
        check(std::strcmp(display.last.rows[6], "HUM:51.0%") == 0, "humidity units");
        check(std::strcmp(display.last.rows[7], "R:BLOCKED_BY_TEST") == 0, "reason forwarded");
        check(output.writes == 1 && display.calls == 1, "render never actuates");
        view.samples.ambient = {0, Health::Missing, stamp};
        view.samples.lamp = {100, Health::Stale, stamp};
        view.samples.temperature = {NAN, Health::Valid, stamp};
        view.samples.humidity.health = Health::Recovering;
        view.samples.feedback = Feedback::Unknown;
        view.reason = nullptr;
        hw.render(view);
        check(std::strcmp(display.last.rows[2], "AMB:-- MISSING") == 0, "missing not zero");
        check(std::strcmp(display.last.rows[3], "LAMP:-- STALE") == 0, "stale not current");
        check(std::strcmp(display.last.rows[5], "TEMP:-- INVALID") == 0, "nonfinite not numeric");
        check(std::strcmp(display.last.rows[6], "HUM:-- RECOVERING") == 0, "recovering not valid");
        check(std::strcmp(display.last.rows[7], "R:--") == 0, "null reason");
        check(std::strcmp(display.last.rows[1], "CMD:ON FB:UNKNOWN") == 0, "unknown not off");
        view.reason = "012345678901234567890123456789";
        hw.render(view);
        check(std::strlen(display.last.rows[7]) == 21, "reason bounded");
        view.reason = "a\nb";
        hw.render(view);
        check(std::strcmp(display.last.rows[7], "R:a?b") == 0, "control byte filtered");

        stamp = 300; source.lamp = 600;
        check(adapter.refresh() && hw.tick(stamp) == Feedback::Pending, "new light first sample");
        stamp = 400;
        check(adapter.refresh() && hw.tick(stamp) == Feedback::On, "new light confirmed");
        check(hw.requestLamp(false, 2) && !output.last, "off request");
        stamp = 500;
        check(adapter.refresh() && hw.tick(stamp) == Feedback::Pending, "post command evidence needed");
        stamp = 600;
        check(adapter.refresh() && hw.tick(stamp) == Feedback::On, "OFF requested but actual still on");
        stamp = 700; source.lamp = 4095;
        check(adapter.refresh() && hw.tick(stamp) == Feedback::Unknown, "saturated feedback unknown");
        check(hw.poll(stamp).lamp.health == Health::Suspect, "health not inferred from command");
        stamp = 1100;
        check(hw.poll(stamp).lamp.health == Health::Stale && hw.tick(stamp) == Feedback::Unknown, "stale without refresh");

        stamp = 200;
        check(!adapter.refresh() && hw.poll(stamp).ambient.health == Health::Missing, "clock rollback invalidates frame");
        check(!hw.requestLamp(true, 3), "clock fault blocks ON");

        stamp = 0;
        FakeLamp unprofiledOutput;
        LampDriver unprofiled(unprofiledOutput, clockMs);
        HardwareAdapter plain(source, {4095, LightDirection::RawForCore, 300, 6000},
                              {100, 2500}, unprofiled, display);
        check(unprofiled.begin(true) && plain.refresh() && plain.requestLamp(true, 1), "bench only");
        check(plain.tick(stamp) == Feedback::Unknown, "default optical profile disabled");
        std::cout << checks << " Hardware adapter and display checks OK\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << '\n';
        return 1;
    }
}
