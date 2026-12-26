#include "esp32_oled_output.hpp"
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
        Esp32OledOutput oled;
        const auto frame = formatOledView({{}, false, false, "TEST"});
        check(!oled.begin() && Wire.begins == 0, "no implicit permit");
        oled.show(frame);
        check(stub_oled::transfers == 0, "disabled show no IO");
        check(!oled.begin(true) && !oled.ready(), "missing OLED");
        check(stub_oled::begins == 0, "no init without ack");
        Wire.responding = 0x3D;
        stub_oled::begin_ok = false;
        check(!oled.begin(true) && !oled.ready(), "library init failure");
        stub_oled::begin_ok = true;
        check(oled.begin(true) && oled.ready() && oled.address() == 0x3D, "alternate address");
        check(Wire.sda == 21 && Wire.scl == 22, "bench pins");
        check(!stub_oled::reset && !stub_oled::periph_begin, "avoid restarting Wire");
        check(stub_oled::text_size == 1 && !stub_oled::wrap, "8 fixed rows");
        oled.show(frame);
        check(stub_oled::transfers == 1 && stub_oled::lines.size() == 8, "complete frame");
        check(stub_oled::cursors.front() == 0 && stub_oled::cursors.back() == 56, "screen height");
        check(stub_oled::lines[1] == "CMD:OFF FB:UNKNOWN", "independent unknown");
        oled.show(frame);
        check(stub_oled::transfers == 1, "no duplicate transfer");
        auto changed = formatOledView({{}, true, true, "TEST"});
        Wire.responding = 0;
        oled.show(changed);
        check(!oled.ready() && stub_oled::transfers == 1, "bus failure stops display");
        oled.show(frame);
        check(stub_oled::transfers == 1, "no automatic retry");
        Wire.responding = 0x3C;
        check(oled.begin(true) && oled.address() == 0x3C, "explicit restart");
        oled.show(frame);
        check(stub_oled::transfers == 2, "frame after restart");
        std::cout << checks << " ESP32 OLED stub checks OK\n";
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "FAIL: " << e.what() << '\n';
        return 1;
    }
}
