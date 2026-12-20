# 專案根目錄執行。只使用已審查的 A 快照、桌面替身與交叉編譯，不連 Broker。
$ErrorActionPreference="Stop"
if (!(Test-Path .venv/p44/a-new/firmware/guava_controller/src/drivers/lamp_driver.hpp)) { throw "Missing reviewed A archive" }
$env:PLATFORMIO_CORE_DIR="$PWD\.venv\board-pio"
$env:PLATFORMIO_BUILD_DIR="$PWD\.venv\board-build"
$env:PLATFORMIO_DISABLE_TELEMETRY="true"
$env:PLATFORMIO_SETTING_ENABLE_TELEMETRY="false"
$env:PYTHONUTF8="1"

$env:PYTHONPATH="."
$env:PYTHONOPTIMIZE="0"
& .\.venv\Scripts\python.exe -B tests/board/fixture.py
if ($LASTEXITCODE) { throw "fixture" }
$env:PYTHONPATH='.'
wsl.exe -d Ubuntu -- g++ -std=c++17 -Wall -Wextra -Werror -DGUAVA_MEASURED=1 -Icontracts/v1 -I.venv/board-input -Ifirmware/guava_controller -I.venv/board-libs/esp32_mock/ArduinoJson/src -I.venv/p44/a-new/firmware/guava_controller/src/drivers tests/board/measured.cpp -o .venv/p44/measured
if($LASTEXITCODE){throw "build measured"}
.\.venv\Scripts\python.exe -B tests/board/verify_station.py
if ($LASTEXITCODE) { throw "verify measured" }
wsl.exe -d Ubuntu -- g++ -std=c++17 -Wall -Wextra -Werror -DARDUINO_ARCH_ESP32 -Itests/board/nvs_stub -Icontracts/v1 -Ifirmware/guava_controller tests/board/nvs.cpp -o .venv/p44/nvs
if($LASTEXITCODE){throw "build nvs"}
wsl.exe -d Ubuntu -- .venv/p44/nvs
if ($LASTEXITCODE) { throw "verify nvs" }
& .\.venv\board-tools\Scripts\pio.exe run -c firmware/station.ini -j 3
if ($LASTEXITCODE) { throw "station cross compile" }
