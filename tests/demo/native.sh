#!/bin/bash
# 由 check.ps1 呼叫，在套用 A 修改檔的副本內編譯。
set -e
cd "$(dirname "$0")/../.."
F="-std=c++17 -Wall -Wextra -Werror -Icontracts/v1 -Ifirmware/guava_controller/src/drivers -Ifirmware/hardware_tests/lamp_stubs"
g++ $F firmware/hardware_tests/test_relay_feedback.cpp -o ../demo-relay
../demo-relay >&2
g++ $F firmware/hardware_tests/test_lamp_driver.cpp -o ../demo-lamp
../demo-lamp >&2
g++ $F firmware/hardware_tests/test_rgb_bench_output.cpp -o ../demo-rgb
../demo-rgb >&2
g++ $F -DGUAVA_MEASURED=1 -Ifirmware/guava_controller -I../board-libs/esp32_mock/ArduinoJson/src tests/demo/scenarios.cpp -o ../demo-scenarios
../demo-scenarios ../demo-schedule.json > ../demo-packets.txt
