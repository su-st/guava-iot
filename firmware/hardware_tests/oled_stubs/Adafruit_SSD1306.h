#pragma once
#include "Wire.h"
#include <string>
#include <vector>
constexpr int SSD1306_SWITCHCAPVCC = 2, SSD1306_WHITE = 1;
namespace stub_oled {
inline bool begin_ok = true;
inline unsigned begins = 0, transfers = 0, clears = 0;
inline uint8_t address = 0;
inline bool reset = true, periph_begin = true;
inline int text_size = 0, text_color = 0;
inline bool wrap = true;
inline std::vector<std::string> lines;
inline std::vector<int> cursors;
}
struct Adafruit_SSD1306 {
    Adafruit_SSD1306(int, int, FakeWire*, int) {}
    bool begin(int, uint8_t addr, bool reset, bool periph_begin) {
        ++stub_oled::begins;
        stub_oled::address = addr;
        stub_oled::reset = reset;
        stub_oled::periph_begin = periph_begin;
        return stub_oled::begin_ok;
    }
    void clearDisplay() { ++stub_oled::clears; stub_oled::lines.clear(); stub_oled::cursors.clear(); }
    void setTextSize(int v) { stub_oled::text_size = v; }
    void setTextColor(int v) { stub_oled::text_color = v; }
    void setTextWrap(bool v) { stub_oled::wrap = v; }
    void setCursor(int, int y) { stub_oled::cursors.push_back(y); }
    void print(const char* line) { stub_oled::lines.emplace_back(line); }
    void display() { ++stub_oled::transfers; }
};
