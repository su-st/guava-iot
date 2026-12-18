#pragma once
#include <cstdint>
namespace guava {
enum class Health { Missing, Valid, Suspect, Invalid, Stale, Recovering };
enum class Feedback { Unknown, Pending, On, Off };
struct Sample {
    float value = 0; // Health::Valid 才可讀取
    Health health = Health::Missing;
    int64_t sampled_ms = 0;
};
struct SampleFrame {
    Sample ambient, lamp, soil, temperature, humidity;
    Feedback feedback = Feedback::Unknown;
};
struct View { SampleFrame samples; bool clock_valid, target_on; const char* reason; };
struct Hardware {
    virtual ~Hardware() = default;
    virtual SampleFrame poll(int64_t mono_ms) = 0;
    virtual bool requestLamp(bool target_on, uint64_t action_id) = 0;
    virtual Feedback tick(int64_t mono_ms) = 0;
    virtual void render(const View& view) = 0;
};
}
