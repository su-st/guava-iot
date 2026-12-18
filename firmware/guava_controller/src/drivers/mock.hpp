#pragma once
#include "hardware.hpp"
namespace guava {
struct Mock final : Hardware {
    SampleFrame injected{};
    bool requested = false;
    uint64_t last_id = 0;
    unsigned calls = 0;
    SampleFrame poll(int64_t) override { return injected; }
    bool requestLamp(bool target, uint64_t id) override {
        if (!id || id < last_id) return false;
        if (id == last_id) return requested == target;
        requested = target;
        last_id = id;
        ++calls;
        return true; // 僅模擬受理，不改光學讀值
    }
    Feedback tick(int64_t) override { return injected.feedback; }
    void render(const View& v) override { last_reason = v.reason; }
    const char* last_reason = nullptr;
};
}
