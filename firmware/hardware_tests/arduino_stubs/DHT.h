#pragma once
#include <cmath>
// 僅模擬本 adapter 使用的 DHT API，不模擬實際訊號或函式庫計時。
#define DHT11 11
namespace stub_dht {
inline int pin = -1, type = -1, begins = 0, temp_calls = 0, hum_calls = 0;
inline float temperature = 26.0f, humidity = 50.0f;
}
class DHT {
public:
    DHT(int pin, int type) {
        stub_dht::pin = pin;
        stub_dht::type = type;
    }
    void begin() { ++stub_dht::begins; }
    float readHumidity() { ++stub_dht::hum_calls; return stub_dht::humidity; }
    float readTemperature() { ++stub_dht::temp_calls; return stub_dht::temperature; }
};
