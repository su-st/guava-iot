// 明確限制編譯單元，不自動收錄任何實體驅動。
#include <WiFi.h> // 讓 PlatformIO 掃描到 Arduino 核心內建的 WiFi
#include <ArduinoJson.h>
#ifdef GUAVA_A_BENCH
#include <DHT.h>
#endif
#include "../guava_controller/guava_controller.ino"
