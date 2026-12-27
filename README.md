# 芭樂園智慧綠光驅蛾裝置

用綠光驅趕夜間危害芭樂的蛾類。裝置會看天色與日落時間自動開關燈，並確認燈真的有亮。這是物聯網課程的期末專題，由 A、B、C、D 四人分工。

> **目前狀態：** `d/demo-relay` 是**有人看管、只接低壓 LED** 的展示版，不是田區正式版。A、B、C、D 的最新成果還沒有全部合併。

## 專題簡介

- **自動開關：** 到了日落時間，而且天色持續變暗，才會開燈。短暫的光線變化不會讓燈一直閃。
- **備援：** 環境光感測器壞掉時，改用中央氣象署的日落時間。
- **確認燈況：** 燈旁另有一顆光線感測器。下了開燈命令卻沒看到光，就關燈並鎖定。
- **手動控制：** 夜間可以從網頁開燈、關燈，時間到會回到自動。
- **環境資料：** 收集光線、溫度、濕度與土壤讀值，在網頁查看歷史紀錄。
- **通知：** 開關燈與異常會送 LINE，展示時使用測試帳號。

展示板在光敏腳位加了 10 kΩ，讀值範圍和沒加電阻的量測板不同，12/22 遮到全暗時只到約 1830，所以開燈門檻另外訂為 ADC 高於 1672，不能和校正分析用的 2867 直接比較。為了展示，只把等待時間由連續 3 分鐘縮短為 20 秒。校正分析的標準是 ADC 2867 以上（相對亮度約 30% 以下）連續 3 分鐘，用在沒加電阻的量測板，還沒有在展示板上測試。

```mermaid
flowchart LR
  S["感測器"] --> E["ESP32 控制"]
  E --> R["繼電器與 LED"]
  R -. 光 .-> S
  E <-->|MQTT| N["Node-RED 平台"]
  C["氣象署日出日落"] --> N
  N --> D["網頁與歷史紀錄"]
  N --> L["LINE 通知"]
```

## 四個人負責的資料夾

| 人員 | 負責 | 主要資料夾 | 說明 |
|---|---|---|---|
| A | 硬體與實板 | `firmware/guava_controller/src/drivers`、`firmware/guava_controller/src/display`、`firmware/hardware_tests` | [A 硬體](docs/team/A_hardware.md) |
| B | 日照計算與校正分析 | `sunset`、`light-calibration` | [B 日照](docs/team/B_solar.md) |
| C | 網頁平台與資料儲存 | `node-red`（`notify` 除外） | [C 平台](docs/team/C_platform.md) |
| D | 控制核心、契約、通知與整合 | `contracts`、`firmware/guava_controller/src/core`、`firmware/board_demo`、`node-red/notify`、`tools`、`tests/core`、`tests/demo` | [D 控制](docs/team/D_controller.md) |

完整的網頁平台目前在 `c/platform` 分支，實測用的氣象署排程在 `b/solar` 分支。

## 接線腳位（第二塊展示板，NodeMCU-32S）

| 元件 | 訊號 | ESP32 腳位 | 注意 |
|---|---|---|---|
| 環境光感測器 | AO | GPIO34 | 腳位到 GND 要接 10 kΩ |
| 燈旁光感測器 | AO | **GPIO35** | 腳位到 GND 要接 10 kΩ，和 LED 一起放在遮光盒內 |
| 土壤感測器 | SIG | GPIO32 | 只有原始讀值，未校正 |
| DHT11 溫濕度 | DATA | GPIO27 | |
| OLED（SSD1306，128×64） | SDA／SCL | GPIO21／GPIO22 | |
| 繼電器 | IN | GPIO25 | IN 到 GND 接下拉電阻，跳帽固定在 **H** |

- 感測器與 OLED 接 **3.3 V**。繼電器用獨立的 **5 V**。所有 GND 要接在一起。
- LED 串 330 Ω，接在繼電器的 **COM 與 NO**。**不可接市電或正式燈具。**
- 跳帽放在 L 會一上電就亮燈，不可使用。改線前先斷電。
- 燈旁原本接 GPIO33，因為拔線時讀值不正確而改到 GPIO35，[原因在這裡](docs/team/D_demo_gpio35.md)。另一塊板的既有韌體仍使用 GPIO33。

## 怎麼執行

以下在 Windows 11 的 PowerShell、專案根目錄執行。

**1. 只想看程式能不能跑（不需要硬體）**　先做下方的「第一次準備」，再跑測試：

```powershell
$env:PYTHONPATH = "."
.\.venv\Scripts\python.exe -m unittest discover -s tests/contracts
```

核心測試還需要 WSL Ubuntu 與 g++，先依「純 C++ 測試」編譯 `runner-linux`：

```powershell
$env:GUAVA_WSL = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core
```

**2. 開啟網頁平台**　切換到 `c/platform` 分支，照該分支的 `node-red/STARTUP.md` 操作。

**3. 建置展示板韌體**　把 `firmware/board_demo/demo.example.json` 複製成 `.venv/demo/demo.local.json`，填入自己的設定與實測值。這個檔案含密碼，不可提交。

```powershell
.\tests\demo\check.ps1
.\.venv\Scripts\python.exe -B tools/demo_station.py check
.\.venv\Scripts\python.exe -B tools/demo_station.py build
```

`build` 只產生映像，不會燒錄。沒有填寫私人設定的版本不會控制燈。燒錄要先備份、量測並由組長核准，步驟見 [上板操作清單](docs/team/D_demo_1223_checklist.md)。

## 測試結果摘要（2026-12-24 實板、12-28 電腦）

| 測試 | 結果 |
|---|---|
| 天黑開燈、變亮關燈（8A、8B） | ✅ 通過 |
| 拔環境光感測器改用備援、接回後恢復（8C、8D） | ✅ 通過 |
| 亮燈時拔燈旁感測器（8E） | ⚠️ 第二版未重測，第一次燒錄已通過 |
| 亮燈時斷繼電器 5 V | ✅ 約 4～5 秒鎖定，接回後沒有再亮 |
| 網頁手動開關燈 | ✅ 通過 |
| 冷上電 10 次、按 EN 11 次（7B） | ✅ 閃 0 次 |
| 異常重置（7C） | ✅ 自動鎖定，斷電後解鎖 |
| 電腦測試（2026-12-28 重跑） | ✅ 401 項通過、0 項失敗、1 項略過，其中核心測試 151 項全部通過。另有 20 支檢查程式全部通過 |

公開的實測版網頁（`flows.measured.json`）預設鎖住燈控，不會送出開關燈命令。12/24 的手動開關燈，是在組長同意並開放燈控的版本上測的。模擬版（`flows.json`）可以操作，但只送模擬命令。

**還沒完成：** 四人成果的整合測試、田區測試、LED 功率與節電量、土壤與光照校正。完整數值、失敗紀錄與限制見 [第二版實板測試結果](docs/team/D_demo_1224_results.md)。

---

以下是開發用的詳細說明，保留各階段的內容。桌面測試預設離線，安裝套件時才需要網路。共同框架的正式韌體入口仍阻止燒錄，請使用桌面 runner。

## 第一次準備

```powershell
py -3.14 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd install --prefix .venv/nr --no-audit --no-fund --ignore-scripts node-red@4.1.20
npm.cmd install --prefix .venv/nr --no-audit --no-fund --ignore-scripts node-red-node-daemon@0.6.0 @flowfuse/node-red-dashboard@1.41.0
```

流程匯入與核心測試需要 Node.js 24 與上述兩行 npm 安裝，少裝第二行的兩個套件會失敗。已有本專案環境可直接測試。每次新開 PowerShell 設定本程序的模組搜尋路徑。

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
