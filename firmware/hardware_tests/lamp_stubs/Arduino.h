#pragma once
#include <vector>
#define HIGH 1
#define LOW 0
#define OUTPUT 1
#define INPUT 0
// 桌面測試專用，紀錄輸出呼叫；不是 Arduino SDK。
namespace lamp_stub {
struct Call { char kind; int pin; int value; };
inline std::vector<Call> calls;
}
inline void digitalWrite(int pin, int value) { lamp_stub::calls.push_back({'W', pin, value}); }
inline void pinMode(int pin, int value) { lamp_stub::calls.push_back({'M', pin, value}); }
