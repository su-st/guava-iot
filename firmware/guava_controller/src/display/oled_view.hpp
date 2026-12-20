#pragma once
#include "hardware.hpp"
#include <cmath>
#include <cstdio>

namespace guava {

// SSD1306 128x64，內建 ASCII 字型 6x8；每行至多 21 字元，8 行。
struct OledFrame {
    char rows[8][22]{};
};

inline const char* oledHealth(Health h) {
    switch (h) {
        case Health::Missing: return "MISSING";
        case Health::Valid: return "VALID";
        case Health::Suspect: return "SUSPECT";
        case Health::Invalid: return "INVALID";
        case Health::Stale: return "STALE";
        case Health::Recovering: return "RECOVERING";
    }
    return "UNKNOWN";
}

inline const char* oledFeedback(Feedback f) {
    switch (f) {
        case Feedback::Pending: return "PENDING";
        case Feedback::On: return "ON";
        case Feedback::Off: return "OFF";
        default: return "UNKNOWN";
    }
}

inline void oledSample(char (&row)[22], const char* label, const Sample& sample,
                       const char* unit, bool decimal) {
    if (sample.health != Health::Valid || !std::isfinite(sample.value)) {
        std::snprintf(row, sizeof row, "%s:-- %s", label,
                      sample.health == Health::Valid ? "INVALID" : oledHealth(sample.health));
    } else {
        std::snprintf(row, sizeof row, decimal ? "%s:%.1f%s" : "%s:%.0f%s",
                      label, static_cast<double>(sample.value), unit);
    }
}

inline OledFrame formatOledView(const View& view) {
    OledFrame out;
    std::snprintf(out.rows[0], 22, "GUAVA CLOCK:%s", view.clock_valid ? "OK" : "INVALID");
    std::snprintf(out.rows[1], 22, "CMD:%s FB:%s", view.target_on ? "ON" : "OFF",
                  oledFeedback(view.samples.feedback));
    oledSample(out.rows[2], "AMB", view.samples.ambient, "", false);
    oledSample(out.rows[3], "LAMP", view.samples.lamp, "", false);
    oledSample(out.rows[4], "SOIL", view.samples.soil, "", false);
    oledSample(out.rows[5], "TEMP", view.samples.temperature, " C", true);
    oledSample(out.rows[6], "HUM", view.samples.humidity, "%", true);
    // D 的 reason 原字串不改。OLED 內建字型僅顯示 ASCII；未知字元以 ? 代替。
    const char* reason = view.reason && *view.reason ? view.reason : "--";
    out.rows[7][0] = 'R';
    out.rows[7][1] = ':';
    for (unsigned i = 0; i < 19 && reason[i]; ++i) {
        const unsigned char c = static_cast<unsigned char>(reason[i]);
        out.rows[7][i + 2] = c >= 32 && c <= 126 ? static_cast<char>(c) : '?';
    }
    return out;
}

struct DisplayOutput {
    virtual ~DisplayOutput() = default;
    virtual void show(const OledFrame& frame) = 0;
};

}
