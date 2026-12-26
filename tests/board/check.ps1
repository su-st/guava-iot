# 在專案根目錄執行，僅建置及離線測試。選填經核對、可信的 B 與 C git archive。
param([string]$Solar, [string]$Platform, [string]$Hardware, [string]$Measured, [string]$Broker)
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
foreach ($test in @("mock","session","recovery","precision","backlog")) {
    wsl.exe -d Ubuntu -- g++ -std=c++17 -Wall -Wextra -Werror -Icontracts/v1 -Ifirmware/guava_controller -I.venv/board-input -I.venv/board-libs/esp32_mock/ArduinoJson/src "tests/board/$test.cpp" -o ".venv/board-$test"
    Assert-BoardResult "build $test"
}
wsl.exe -d Ubuntu -- .venv/board-mock
Assert-BoardResult "mock"
wsl.exe -d Ubuntu -- .venv/board-recovery
Assert-BoardResult "recovery"
wsl.exe -d Ubuntu -- .venv/board-backlog
Assert-BoardResult "backlog"
$sample = @()
if ($Solar) { $sample += "$Solar/sunset/examples/schedule.simulation.json" }
& $py -B tests/board/precision.py @sample
Assert-BoardResult "R5"
& $py -B tests/board/interop.py
Assert-BoardResult "session"
$options = @()
if ($Solar) { $options += @("--solar",$Solar) }
if ($Platform) { $options += @("--platform",$Platform) }
if ($Broker) {
    if (!$Platform) { throw "需提供已審查的平台副本" }
    $options += @("--broker",$Broker)
}
if ($options.Count) {
    & $py -B tests/board/interop.py @options
    Assert-BoardResult "cross-module"
}
if ($Measured -and !$Hardware) { throw "重播需要 A 採集副本" }
if ($Hardware) {
    & $py -B tests/board/bench_config.py $Hardware
    Assert-BoardResult "A snapshot"
    & .\.venv\board-tools\Scripts\pio.exe run -c .venv/a_d.ini -j 3
    Assert-BoardResult "read only bench"
    wsl.exe -d Ubuntu -- g++ -std=c++17 -Wall -Wextra -Werror -Icontracts/v1 -Ifirmware/guava_controller -I.venv/board-input "-I$Hardware/firmware/guava_controller/src/drivers" tests/board/acquisition.cpp -o .venv/acquisition
    Assert-BoardResult "build acquisition"
    wsl.exe -d Ubuntu -- .venv/acquisition
    Assert-BoardResult "acquisition"
    if ($Measured) {
        & $py -B tests/board/replay_measured.py $Measured
        Assert-BoardResult "replay"
    }
}
