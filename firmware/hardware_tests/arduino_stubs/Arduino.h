#pragma once
#include <cstdint>
// 只供桌面接口測試；不可用於實板編譯。
namespace stub_arduino {
inline int adc_bits = 0;
inline int adc_calls = 0;
inline int last_pin = -1;
inline int adc_value = 2000;
}
inline void analogReadResolution(int bits) { stub_arduino::adc_bits = bits; }
inline int analogRead(int pin) {
    ++stub_arduino::adc_calls;
    stub_arduino::last_pin = pin;
    return stub_arduino::adc_value;
}
