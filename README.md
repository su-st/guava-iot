# 芭樂園智慧綠光驅蛾裝置

第二階段共同框架。Windows 11，所有指令從專案根目錄的 PowerShell 執行。預設完全離線，安裝套件時才需網路。無 GPIO、LINE、氣象署或 Broker 連線。韌體入口刻意阻止燒錄，請使用桌面 runner。

## 第一次準備

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd install --prefix .venv/nr --no-audit --no-fund --ignore-scripts node-red@4.1.20
```

只有驗證流程匯入需要 Node.js 24 與上述 npm 安裝。已有本專案環境可直接測試。每次新開 PowerShell 設定本程序的模組搜尋路徑。

```powershell
$env:PYTHONPATH = "."
$py = ".\.venv\Scripts\python.exe"
& $py -m unittest discover -s tests/contracts -v
& $py -m sunset.daily
& $py -m unittest discover -s tests/platform -v
& $py node-red/storage/demo.py
node tests/platform/import.cjs
```

預期依序為契約測試、單筆模擬排程、資料往返測試、simulation 6、Node-RED OK。SQLite 與 CSV 在 data/simulated/output。示範程式重跑不新增相同資料，若要保留不同版本請先備份既有輸出。

### 純 C++ 測試（二選一）

有 Visual Studio C++ 桌面工具及 Windows SDK 時執行：

```powershell
.\tests\core\build.cmd
if ($LASTEXITCODE -eq 0) { & $py tests/replay/scenarios.py }
```

本機 Windows 原生執行受應用程式控制限制，維持防護。已有 WSL Ubuntu 及 g++ 13 時可另行編譯 Linux 目標：

```powershell
wsl.exe -d Ubuntu -- g++ -std=c++17 -Wall -Wextra -Icontracts/v1 -Ifirmware/guava_controller/src/core -Ifirmware/guava_controller/src/drivers tests/replay/runner.cpp -o .venv/runner-linux
if ($LASTEXITCODE -eq 0) { $env:PYTHONPATH='.'; .\.venv\Scripts\python.exe tests/replay/scenarios.py --wsl }
```

模擬器將合成樣本序列送入 tests/replay/runner.cpp。每輪輸出目標、策略、正常來源、新增與解除故障位元及獨立光學讀值。若編譯失敗勿沿用舊檔。重播實測檔的遮蔽、資料適用性與統計留給 B/D。

## 開發入口

- [架構](docs/architecture.md) · [契約與容量](docs/mqtt-v1.md) · [驗收追溯](docs/test-plan.md) · [實際結果與檔案清單](docs/phase2-report.md)
- [A 硬體](docs/team/A_hardware.md) · [B 日照](docs/team/B_solar.md) · [C 平台](docs/team/C_platform.md) · [D 控制](docs/team/D_controller.md)
- [GitHub 新手流程](docs/github.md) · [AI 協作規則](AGENTS.md)

設定範本只列鍵名與未核定值。config/simulation.json 和 examples/valid 僅供模擬。原規格由組內另行提供，不放公開庫。

## 控制修正 2.1

基準測試之外，執行 `& $py tests/replay/scenarios.py --wsl --edges` 驗證合併審查的 3 組、17 步。使用 Windows 原生執行檔時移除 `--wsl`。詳見 [測試追溯表](docs/test-plan.md)。

保留第二階段的歷史報告。這次更新 8 個檔案，無需改 MQTT。請重新編譯 runner 後再跑 scenarios.py，預期 43 cases 123 steps。詳見 docs/architecture.md 末節。正式硬體仍停用。

## 第五批聯測建置（Windows 11）

A+D 完整版請使用 **integration/bench-1221** 的指定提交。d/board 僅含 D 修正及 Mock，沒有 A 實作。整合分支透過 Git 合併保留 A 37089d5，無需另解壓驅動。未推送前由 D 提供已核對的本機 Git 來源或 bundle，不能從 GitHub 取得本機提交。使用新的短路徑目錄，先比對 D 提供的整合 SHA。不要在個人分支執行合併。

在 Windows PowerShell 依次執行，每行必須成功才繼續。先備妥 Git、Python 3.14、Node.js 22、WSL Ubuntu 與 g++（C++17）。首次下載需網路。請勿停用執行政策或 assert。若只做純編譯，不需 WSL 及 Node。

```powershell
git clone --single-branch -b integration/bench-1221 "<D提供的Git來源>" C:\guava-bench-clean
Set-Location C:\guava-bench-clean
git rev-parse HEAD
git status --short
git merge-base --is-ancestor 37089d5 HEAD
if ($LASTEXITCODE) { throw "A history missing" }
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
python -m venv .venv/board-tools
.\.venv\board-tools\Scripts\python.exe -m pip install platformio==6.2.0
$env:PYTHONPATH='.'
$env:PYTHONUTF8='1'
$env:PLATFORMIO_CORE_DIR="$PWD\.venv\board-pio"
$env:PLATFORMIO_SETTING_ENABLE_TELEMETRY='false'
.\.venv\Scripts\python.exe -B tests/board/fixture.py
.\.venv\board-tools\Scripts\pio.exe run -c firmware/board.ini -e esp32_mock -j 3
.\.venv\board-tools\Scripts\pio.exe run -c firmware/station.ini -e station_read -e station_rgb -j 3
```

整合測試執行下列兩行，會再次建置。預期 backlog 漏報及孤立恢復都是 0，原恢復測試 active=1 recovered=4。唯讀已初始化情境 persistedLock=0，接輸出但光學未知時 persistedLock=1，全部 pinON=0。

```powershell
& .\tests\board\check.ps1
& .\tests\board\check_station.ps1
```

兩個 ini 固定 espressif32 6.10.0、Arduino-ESP32 2.0.17、ArduinoJson 7.4.2、DHT 1.4.7、Unified Sensor 1.2.0。station 另固定 BusIO 1.17.4、GFX 2.0.1、SSD1306 2.5.18。兩個 station 皆禁止 ON、上傳及擦除。沒有設定只會印 NO_STATION。範本見 firmware/board_station/private_station.example.hpp。不要提交設定、含密鑰映像或實測資料。上板前必讀 [實機驗收](docs/team/D_bench_acceptance.md)。第三批歷史測試另見 tests/board/batch3.md，選用的 Broker 測試才需要 Mosquitto 2.0.18 和 paho-mqtt 2.1.0。
