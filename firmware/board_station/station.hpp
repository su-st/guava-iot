#pragma once
#include "src/board/network.hpp"
#include "src/board/bench.hpp"

namespace guava::board {
// 由本機私有設定交付，零初始化無法開機聯測。不得把帳密寫入追蹤檔。
struct Station {
    Lab lab{};
    SensorProfile sensors{};
    AcquisitionTiming timing{};
    SoilProfile soil{};
    OpticalProfile optics{};
    NightPolicy night{};
    Policy policy{};
    FeedbackPolicy feedback{};
    uint64_t profile=0, expectedDevice=0;
    bool inputsVerified=false, rgbOffVerified=false;
    bool oledVerified=false;
};
}
