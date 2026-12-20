#pragma once
#include "hardware.hpp"
#include <cmath>
#include <algorithm>
namespace guava::board {
enum class Probe { Unknown, ResistiveFork, CapacitiveV12 };
enum class WetDirection { Unknown, Lower, Higher };
// 型號與校正綁定。換探針需重新校正，未校正僅回報原始值。
struct SoilProfile {
    Probe installed=Probe::Unknown, calibrated=Probe::Unknown;
    WetDirection wetter=WetDirection::Unknown;
    int dry=-1, wet=-1, adcMax=-1;
    bool relative(const Sample& s,float& pct) const {
        if (installed==Probe::Unknown || installed!=calibrated ||
            dry<0 || wet<0 || dry>adcMax || wet>adcMax ||
            !((wetter==WetDirection::Lower && wet<dry) ||
              (wetter==WetDirection::Higher && wet>dry)) ||
            s.health!=Health::Valid || !std::isfinite(s.value) ||
            s.value<std::min(dry,wet) || s.value>std::max(dry,wet)) return false;
        pct=100.f*(s.value-dry)/(wet-dry);
        return true;
    }
};
}
