# 在專案根目錄執行，僅建置及離線測試。選填經核對、可信的 B 與 C git archive。
param([string]$Solar, [string]$Platform)
$ErrorActionPreference = "Stop"
$env:PLATFORMIO_CORE_DIR = "$PWD\.venv\board-pio"
$env:PLATFORMIO_BUILD_DIR = "$PWD\.venv\board-build"
$env:PLATFORMIO_SETTING_ENABLE_TELEMETRY = "false"
$env:PYTHONPATH = "."
$env:PYTHONUTF8 = "1"
$env:PYTHONOPTIMIZE = "0"
$py = ".\.venv\Scripts\python.exe"
function Assert-BoardResult([string]$step) {
    if ($LASTEXITCODE -ne 0) { throw "$step failed ($LASTEXITCODE)" }
}
& $py -B tests/board/fixture.py
Assert-BoardResult "fixture"
& .\.venv\board-tools\Scripts\pio.exe run -c firmware/board.ini -j 3
Assert-BoardResult "ESP32 mock"
& $py -B tests/board/guards.py
Assert-BoardResult "safety gates"
foreach ($test in @("mock","session")) {
    wsl.exe -d Ubuntu -- g++ -std=c++17 -Wall -Wextra -Werror -Icontracts/v1 -Ifirmware/guava_controller -I.venv/board-input -I.venv/board-libs/esp32_mock/ArduinoJson/src "tests/board/$test.cpp" -o ".venv/board-$test"
    Assert-BoardResult "build $test"
}
wsl.exe -d Ubuntu -- .venv/board-mock
Assert-BoardResult "mock"
& $py -B tests/board/interop.py
Assert-BoardResult "session"
$options = @()
if ($Solar) { $options += @("--solar",$Solar) }
if ($Platform) { $options += @("--platform",$Platform) }
if ($options.Count) {
    & $py -B tests/board/interop.py @options
    Assert-BoardResult "cross-module"
}
