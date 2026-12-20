#include "esp32_rgb_bench_output.hpp"
#include <iostream>
#include <stdexcept>
using namespace guava;

static int checks = 0;
static int64_t clock_ms = 0;
static int64_t readClock() { return clock_ms; }
static void check(bool ok, const char* what) { ++checks; if (!ok) throw std::runtime_error(what); }
int main() {
    try {
        Esp32RgbBenchOutput output;
        LampDriver driver(output, readClock);
        auto& calls = lamp_stub::calls;
        check(!output.write(true) && calls.empty(), "no pre-init output");
        check(!driver.begin() && calls.empty(), "default disabled");
        check(driver.begin(true) && calls.size() == 3, "boot off configured");
        check(calls[0].kind == 'W' && calls[0].value == HIGH &&
              calls[1].kind == 'M' && calls[1].value == OUTPUT &&
              calls[2].kind == 'W' && calls[2].value == HIGH, "preload and off sequence");
        check(driver.requestLamp(true, 1) && calls.size() == 4 && calls.back().value == LOW,
              "RGB active low");
        check(driver.requestLamp(true, 1) && calls.size() == 4, "idempotent hardware call");
        check(driver.requestLamp(false, 2) && calls.size() == 5 && calls.back().value == HIGH,
              "RGB off high");
        check(driver.latest() == Feedback::Unknown, "GPIO never confirms optics");
        bool only18 = true;
        for (const auto& c : calls) only18 = only18 && c.pin == 18;
        check(only18, "no relay or other pins touched");
        std::cout << checks << " RGB bench output stub checks OK\n";
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << "\n";
        return 1;
    }
}
