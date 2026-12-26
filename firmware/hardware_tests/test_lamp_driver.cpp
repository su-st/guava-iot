#include "lamp_driver.hpp"
#include <iostream>
#include <stdexcept>

using namespace guava;
static int checks = 0;
static int64_t clock_ms = 0;
static int64_t readClock() { return clock_ms; }
static void check(bool ok, const char* what) { ++checks; if (!ok) throw std::runtime_error(what); }

struct Output final : LampOutput {
    unsigned initializations = 0, calls = 0;
    bool target = false, fail = false, rewind_after_write = false;
    bool beginOff() override { ++initializations; target = false; return !fail; }
    bool write(bool on) override {
        ++calls;
        if (fail) return false;
        target = on;
        if (rewind_after_write) { --clock_ms; rewind_after_write = false; }
        return true;
    }
};

static OpticalProfile profile() {
    // 合成參數，刻意與實測值不同，不得當作實板門檻。
    return {true, 4095, 1000, 2000, 400, 700, 1000, 1400,
            100, 3000, 30, 1500, 2};
}
static RawSensorFrame snapshot(float ambient, float lamp, int64_t stamp, int64_t lamp_stamp = -1) {
    RawSensorFrame raw;
    raw.ambient = {ambient, Health::Valid, stamp};
    raw.lamp = {lamp, Health::Valid, lamp_stamp < 0 ? stamp : lamp_stamp};
    return raw;
}
static Feedback observe(LampDriver& driver, float a, float l, int64_t stamp,
                        int64_t lamp_stamp = -1, Health lamp_health = Health::Valid) {
    auto raw = snapshot(a, l, stamp, lamp_stamp);
    raw.lamp.health = lamp_health;
    SensorSampler sampler({4095, LightDirection::BrighterLower, 3000, 6000});
    sampler.update(raw);
    return driver.tick(clock_ms, raw, sampler.poll(clock_ms));
}

int main() {
    try {
        Output out;
        LampDriver d(out, readClock, profile());
        check(!d.begin() && out.initializations == 0, "default no output");
        check(!d.requestLamp(true, 1) && out.calls == 0, "not initialized");
        check(d.begin(true) && out.initializations == 1 && !out.target, "boot explicit off");
        check(!d.requestLamp(true, 0), "reject zero id");
        check(observe(d, 1500, 500, 0) == Feedback::Pending, "boot stabilization");
        clock_ms = 100;
        check(observe(d, 1500, 500, 100) == Feedback::Pending, "first bright sample");
        clock_ms = 1100;
        check(observe(d, 1500, 500, 1100) == Feedback::On, "boot off but optically bright");
        check(d.requestLamp(true, 1) && out.calls == 1 && out.target, "ON accepted");
        check(d.requestLamp(true, 1) && out.calls == 1, "duplicate id no IO");
        check(!d.requestLamp(false, 1) && out.calls == 1, "conflicting id rejected");
        check(observe(d, 1500, 1200, 1100) == Feedback::Pending, "before settle");
        clock_ms = 1200;
        check(observe(d, 1500, 1200, 1100) == Feedback::Unknown, "pre-command evidence rejected");
        check(observe(d, 1500, 1200, 1200) == Feedback::Pending, "first dark sample");
        check(observe(d, 1500, 1200, 1200) == Feedback::Pending, "duplicate cannot confirm");
        clock_ms = 2200;
        check(observe(d, 1500, 1200, 2200) == Feedback::Off, "ON command but optical off");
        check(d.requestLamp(false, 2) && !out.target && out.calls == 2, "OFF preempts");
        check(!d.requestLamp(true, 1) && out.calls == 2, "stale ID rejected");
        clock_ms = 2300;
        check(observe(d, 1500, 500, 2300) == Feedback::Pending, "off with light candidate");
        clock_ms = 3300;
        check(observe(d, 1500, 500, 3300) == Feedback::On, "OFF but optically on");
        check(observe(d, 3500, 500, 3300) == Feedback::Unknown, "changed equal stamp");
        clock_ms = 4300;
        check(observe(d, 3500, 500, 4300) == Feedback::Unknown, "outside ambient reference");
        clock_ms = 5300;
        check(observe(d, 1500, 850, 5300) == Feedback::Unknown, "ambiguous brightness");
        clock_ms = 6300;
        check(observe(d, 1500, 4095, 6300) == Feedback::Unknown, "saturation");
        clock_ms = 7300;
        check(observe(d, 1500, 500, 7300, -1, Health::Missing) == Feedback::Unknown, "missing");
        clock_ms = 8300;
        check(observe(d, 1500, 500, 8300, 8200) == Feedback::Unknown, "pair skew");
        check(observe(d, 1500, 500, 8300, 8400) == Feedback::Unknown, "future sample");
        check(observe(d, 1500, 500, 8300) == Feedback::Pending, "fresh after invalid");
        clock_ms = 10300;
        check(observe(d, 1500, 500, 10300) == Feedback::Pending, "gap resets count");
        clock_ms = 11300;
        check(observe(d, 1500, 500, 11300) == Feedback::On, "two consecutive samples");
        check(observe(d, 1500, 500, 11300) == Feedback::On, "duplicate retains only fresh result");
        clock_ms = 14301;
        check(observe(d, 1500, 500, 11300) == Feedback::Unknown, "stale invalidated");
        check(observe(d, 1500, 500, 10300) == Feedback::Unknown, "out of order/stale");
        check(d.requestLamp(false, 3) && out.calls == 2, "new same target no write");
        check(d.latest() == Feedback::Unknown, "new generation invalidates old evidence");
        out.fail = true;
        check(!d.requestLamp(true, 4) && out.calls == 3, "failed write reported");
        check(!d.requestLamp(true, 4) && out.calls == 3, "failed id no retry");
        out.fail = false;
        check(d.requestLamp(false, 5) && out.calls == 4 && !out.target, "new OFF after failure");
        clock_ms = 14300;
        check(observe(d, 1500, 500, 14300) == Feedback::Unknown && d.clockFault(), "clock regression");
        check(!d.requestLamp(true, 6) && out.calls == 4, "fault blocks ON");
        check(d.requestLamp(false, 7) && out.calls == 5 && !out.target, "fault still allows safe OFF");
        clock_ms = 20000;
        Output out2;
        LampDriver uncal(out2, readClock);
        check(uncal.begin(true), "bench allowed without calibrated optics");
        clock_ms = 21000;
        check(observe(uncal, 1500, 500, 21000) == Feedback::Unknown, "default profile never confirms");
        auto invalid = profile(); invalid.on_max = 1200;
        check(!LampOptical(invalid).profileValid(), "overlapping bands blocked");
        invalid = profile(); invalid.required_samples = 1;
        check(!LampOptical(invalid).profileValid(), "no single sample confirmation");
        Output out3;
        LampDriver rewind(out3, readClock, profile());
        check(rewind.begin(true), "clock failure during write scenario");
        out3.rewind_after_write = true;
        check(!rewind.requestLamp(true, 1) && rewind.clockFault() && !out3.target && out3.calls == 2,
              "clock fails after ON, attempts OFF");
        std::cout << checks << " lamp driver checks OK\n";
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << "\n";
        return 1;
    }
}
