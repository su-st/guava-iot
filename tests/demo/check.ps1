# 專案根目錄執行。離線測試與交叉編譯，不連 Broker、不連 LINE、不存取 COM、不上傳。
# A 的修改檔只套用到 .venv/tree 副本。A 已自行套用並提交後，副本直接使用現有檔案。
$ErrorActionPreference="Stop"
$env:PLATFORMIO_CORE_DIR="$PWD\.venv\board-pio"
$env:PLATFORMIO_LIBDEPS_DIR="$PWD\.venv\board-libs"
$env:PLATFORMIO_SETTING_ENABLE_TELEMETRY="false"
$env:PYTHONPATH="."; $env:PYTHONUTF8="1"; $env:PYTHONOPTIMIZE="0"
$py=".\.venv\Scripts\python.exe"
function Assert-Step([string]$step) { if ($LASTEXITCODE -ne 0) { throw "$step failed ($LASTEXITCODE)" } }
& $py -B tests/demo/tree.py; Assert-Step "copy"
& $py -B tests/demo/test_config.py; Assert-Step "config"
& $py -B tests/demo/fixture.py .venv/demo-schedule.json; Assert-Step "fixture"
wsl.exe -d Ubuntu -- bash .venv/tree/tests/demo/native.sh; Assert-Step "native"
& $py -B tests/demo/verify.py .venv/demo-packets.txt; Assert-Step "contract"
node --test tests/demo/line_test.test.cjs; Assert-Step "LINE test channel"
node tests/demo/nodered.cjs; Assert-Step "Node-RED no credentials"
node tests/demo/nodered.cjs fake; Assert-Step "Node-RED fake HTTP"
$root="$PWD"
Push-Location .venv/tree
try {
    foreach ($local in @($false,$true)) { # 公開建置（不碰 GPIO25）與合成設定建置
        $env:PLATFORMIO_BUILD_DIR="$root\.venv\demo-build-$local"
        $env:PLATFORMIO_BUILD_FLAGS=if ($local) { "-DGUAVA_LOCAL_DEMO=1 -Iprivate-fixture" } else { "" }
        & "$root\.venv\board-tools\Scripts\pio.exe" run -c firmware/demo.ini -j 3
        Assert-Step "cross compile local=$local"
    }
} finally {
    Pop-Location
    Remove-Item Env:PLATFORMIO_BUILD_FLAGS,Env:PLATFORMIO_BUILD_DIR,Env:PLATFORMIO_LIBDEPS_DIR -ErrorAction SilentlyContinue
}
Write-Output "DEMO OFFLINE OK"
