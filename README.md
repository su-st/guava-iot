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
