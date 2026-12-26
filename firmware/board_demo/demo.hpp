#pragma once
#include "../board_station/station.hpp"
#include "src/board/demo.hpp"

namespace guava::board {
// 由 tools/demo_station.py 產生於 .venv/demo，不進 Git。零初始化無法開燈。
struct Demo {
    Station station{};
    DemoGate gate{};
    bool relayActiveLow=false;
    // 第二階段 R7。預設關閉，第一階段實拍通過後才由設定開啟。
    bool manualOn=false;
    int64_t manualMaxS=0; // 單次手動 ON 上限秒數，到期回 AUTO
};
}
