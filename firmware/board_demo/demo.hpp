#pragma once
#include "../board_station/station.hpp"
#include "src/board/demo.hpp"

namespace guava::board {
// 由 tools/demo_station.py 產生於 .venv/demo，不進 Git。零初始化無法開燈。
struct Demo {
    Station station{};
    DemoGate gate{};
    bool relayActiveLow=false;
    bool manualOn=false; // 第二階段 R7 才開啟
};
}
