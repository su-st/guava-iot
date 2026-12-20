"""從 v1.1 驗證通過的離線排程生成 C++ 測試輸入，僅寫入忽略目錄。"""
import json
import sys
from pathlib import Path

from contracts.v1.validate import BASE, SIM, Receiver, time
from firmware.guava_controller.src.mqtt.snapshot import fields


def generate(path):
    rx = Receiver()
    packet = rx.accept(path.read_bytes(), rx.topic("schedule"), time(SIM["now"]), True)
    if packet["data_source"] != "simulation" or packet["device_id"] != "esp01":
        raise ValueError("simulation only")
    v = fields(packet)
    def numbers(items):
        return ", ".join(map(str, items))

    days = []
    for k in (4, 9, 14):
        days.append(f"{{{v[k]}, {{{numbers(v[k+1:k+3])}}}, {{{numbers(v[k+3:k+5])}}}}}")
    config = json.dumps(packet["config_version"].encode().hex())
    if len(config) > 258:
        raise ValueError("config_version")
    return f"""#pragma once
#include "src/core/planner.hpp"
namespace board_test {{
using namespace guava;
constexpr Snapshot schedule{{{numbers(v[:4])}, {{{', '.join(days)}}},
    {{{numbers(v[19:23])}, {str(bool(v[23])).lower()},
      {{{numbers(v[24:30])}, static_cast<NormalSource>({v[30]})}}, {config}}}}};
constexpr Policy policy{{0,0,{SIM['dark_s']},{SIM['bright_s']},{SIM['max_gap_s']},
                           {SIM['max_lease_s']},{SIM['recovery_samples']}}};
}}
"""


if __name__ == "__main__":
    target = Path(".venv/board-input/fixture.hpp")
    target.parent.mkdir(exist_ok=True, parents=True)
    target.write_text(generate(Path(sys.argv[1]) if len(sys.argv) > 1 else
                               BASE / "examples/valid/schedule.json"), encoding="utf8")
