# C 平台啟動與操作說明

給組員與錄影用：照順序做就能在自己的電腦開出平台網頁。全部只在本機（127.0.0.1），不開放區網、不改防火牆、不接 LINE、氣象署或實體裝置。目前資料都由 C 的「模擬裝置」產生，畫面會標示「模擬資料，非實測」。

所有指令都在**專案根目錄**的 PowerShell 執行（例如 `C:\...\guava-iot`）。

## 1. 第一次安裝（每台電腦做一次）

| 項目 | 指令 | 確認方式 |
|---|---|---|
| Python 環境與 Node-RED | 依根目錄 [README](../README.md)「第一次準備」 | `.\.venv\Scripts\python.exe --version` 顯示 3.14 |
| Node-RED 外掛（Dashboard、常駐程式節點） | `npm.cmd install --prefix .venv/nr --no-audit --no-fund --ignore-scripts node-red-node-daemon@0.6.0 @flowfuse/node-red-dashboard@1.41.0` | `.venv\nr\node_modules\@flowfuse` 資料夾存在 |
| Mosquitto 2.x（MQTT Broker） | `winget install EclipseFoundation.Mosquitto` | `sc.exe query mosquitto` 顯示 `RUNNING` |

Mosquitto 安裝後是 Windows 服務、開機自動啟動，預設只聽本機 127.0.0.1:1883，不需要改設定檔。

## 2. 每次啟動

```powershell
sc.exe query mosquitto          # 確認 STATE 是 RUNNING；不是的話用系統管理員執行 sc.exe start mosquitto
.\node-red\start.ps1            # 啟動平台，這個視窗要保持開著
```

看到下面兩行就代表成功（約 10 秒）：

```
[info] Started flows
[info] [mqtt-broker:本機 Broker（模擬）] Connected to broker: guava-platform-sim@mqtt://127.0.0.1:1883
```

接著用瀏覽器打開 **http://127.0.0.1:1880/dashboard** 。

`start.ps1` 用 `node-red/flows.json` 的副本執行（放在 `.venv/nr-run`），在 Node-RED 編輯器（http://127.0.0.1:1880）部署的修改**不會**寫回 repo。

### 有 A 核定的綠光功率時（選用）

節能頁只有在設定功率後才算 kWh。請用 A 核定的數值，不要自己猜：

```powershell
$env:LAMP_POWER_W = "核定瓦數"     # 只影響這個 PowerShell 視窗
.\node-red\start.ps1
```

沒設定時頁面只列開燈時數，可在頁面上輸入假設功率，結果會標「假設」。

## 3. 七個頁面看什麼

| 頁面 | 看什麼 | 正常時的樣子 |
|---|---|---|
| 總覽 | 最上排四格：燈具實際狀態、控制策略、裝置連線、資料有效性；下方感測、控制、最近 5 筆紀錄 | 裝置「上線」、資料「全部有效」，每 10 秒更新 |
| 環境監控 | 六項感測值（ADC 原始值，照度沒有驗證模型所以顯示「不提供」）、每個來源各自的健康狀態 | 各來源「有效」 |
| 燈具控制 | 手動開燈／關燈／返回自動；四步進度：送出 → 裝置回應（ACK）→ 燈旁光感確認 → 結果判定 | 按下後約 2 秒走到「成功」 |
| 日照排程 | 排程版本、來源、有效期限、三天日出日落、日落校正 | 沒收到排程時顯示「尚未收到」（模擬裝置不送排程） |
| 歷史紀錄 | 上方查資料庫（類型、時間範圍、筆數）並可下載 CSV；下方是這次啟動後的即時紀錄 | 查詢後列出筆數與內容 |
| 節能估算 | 每晚 18:00–06:00 的確認亮燈時數、失聯／未知時數、節省 kWh | 沒有完整一晚資料時顯示「無資料」或「尚未開始」，這是正常的 |
| 設備診斷 | MQTT、入庫程式、裝置、資料庫寫入、拒收、通知子流程、時鐘 | 各列綠色；拒收「無」 |

右上角按鈕切換主題：跟隨系統 → 淺色 → 深色（記在瀏覽器）。手機寬度時左側選單會收成左上角按鈕。

## 4. 示範流程（錄影約 3 分鐘）

1. **總覽**：說明最上排四格是「先看這裡」的狀態，黃色條代表目前是模擬資料。
2. **燈具控制**：按「手動關燈」，指著四步依序變綠，說明「按鈕只送出要求，燈是否真的滅以燈旁光感為準」。再按「返回自動」。
3. **環境監控**：說明照度不提供是因為沒有驗證過的換算模型，只用 ADC 判斷，不顯示假數字。
4. **示範拒收與事件**：另開一個 PowerShell（專案根目錄）執行：

   ```powershell
   $pub = "C:\Program Files\mosquitto\mosquitto_pub.exe"
   & $pub -h 127.0.0.1 -p 1883 -q 1 -t guava/sim/esp01/status -f contracts\v1\examples\invalid\semantic\boot.json
   & $pub -h 127.0.0.1 -p 1883 -q 1 -t guava/sim/esp01/event  -f contracts\v1\examples\valid\event.json
   ```

   到**設備診斷**：拒收多 1 筆並顯示中文原因；通知子流程（D）顯示「已交 1 筆・僅模擬」。同一則事件再送一次不會重複通知。
5. **歷史紀錄**：類型選「命令」按查詢，再按「匯出 CSV」。
6. **節能估算**：說明算法寫在頁面上方，有缺口的夜晚只列範圍，不會把未知當關燈。

`contracts\v1\examples\valid\schedule.json` 的日期固定在 12/22，直接送出會因為「已過期（expired）」被拒收，這是驗證有效期限的正常結果。

## 5. 匯出資料（交給 B 或報告用）

網頁：歷史紀錄 → 選類型與時間 → 查詢 → 匯出 CSV（Excel 可直接開，中文不亂碼）。

命令列（輸出到 `data/simulated/output`，該資料夾不會上傳 GitHub）：

```powershell
.\.venv\Scripts\python.exe node-red/storage/query.py --csv data/simulated/output/messages.csv --kind telemetry --since 2026-12-19T17:00 --until 2026-12-19T18:00
.\.venv\Scripts\python.exe node-red/storage/energy.py --end 2026-12-19 --days 7 --csv data/simulated/output/nights.csv
```

CSV 欄位：device, boot, kind, seq, occurred（裝置時間）, received（平台收到時間）, body（完整原始 JSON）。

## 6. 關閉

在執行 `start.ps1` 的視窗按 **Ctrl + C**。Mosquitto 服務可以不用關。

資料庫在 `data/simulated/output/platform.sqlite`，重啟平台不會清空。要從乾淨狀態重來：先關平台，再刪除這個檔案（只有模擬資料，不會上傳 GitHub）。

## 6.1 與 D runner 聯測（D_to_C_1222）

一次只開一個裝置：停用 C 模擬 ESP32，boot 只從可信設定檔讀取，載入 D 新版通知子流程。仍只用 `guava/sim/esp01/`、隔離資料庫、模擬通知。

1. 與 D 約定這次的裝置 boot、主機 boot，寫進本機設定檔（git 已忽略，不要提交）：
   ```powershell
   '{"device_boot": "<D 給的裝置 boot>", "host_boot": "<約定的主機 boot>"}' | Set-Content -Encoding utf8 data/simulated/output/boot-lab.json
   ```
2. 用 D 的 `build.cjs` 組出新版流程（子流程 ID 保留 `a124000000000003`），再做測試站：
   ```powershell
   .\.venv\Scripts\python.exe node-red/merge.py --d-build ../guava-iot-d-review/node-red/notify/build.cjs --boot <裝置 boot> --out .venv/joint.json
   .\.venv\Scripts\python.exe .venv/nr-lab/make_lab.py .venv/joint.json
   .\.venv\Scripts\python.exe node-red/ui/build_ui.py .venv/nr-lab/flows.json --db data/simulated/output/joint.sqlite --boot-file data/simulated/output/boot-lab.json --no-sim-device
   ```
3. 啟動隔離 Broker（1884）與測試站（1881），開 http://127.0.0.1:1881/dashboard 。
4. D 重開裝置（換代）時：改 `boot-lab.json`，入庫程式收到下一筆訊息就換代（清即時狀態、舊命令作廢、舊開機 ACK 拒收）。通知子流程的 boot 是建置時帶入，需重做第 2 步並重啟測試站。

判定規則：ACK、裝置動作、燈旁光學確認分開顯示；已受理不會 30 秒變逾時，180 秒內沒有同命令確認事件或 ACK 之後新鮮一致的回饋才判「未確認」。較舊 seq、已結束命令的 ACK 只歸檔。

## 7. 常見問題

| 狀況 | 原因與處理 |
|---|---|
| `start.ps1` 顯示 `Unable to listen on http://127.0.0.1:1880/`、`port in use` | 已經有一個平台在跑。找到原本的視窗按 Ctrl+C，或直接使用已開的那個 |
| 設備診斷「MQTT Broker」不是已連線 | Mosquitto 沒啟動：`sc.exe query mosquitto` 檢查，系統管理員執行 `sc.exe start mosquitto` |
| 總覽裝置顯示「尚無資料」超過 20 秒 | 模擬裝置每 10 秒送一次；確認 MQTT 已連線，或重新整理網頁 |
| 歷史查詢顯示「找不到資料庫」 | 平台還沒收到任何訊息，等一筆遙測進來再查 |
| 歷史／節能顯示「沒有回應（exec）」 | `.venv\Scripts\python.exe` 不存在或路徑不對，依第 1 節重建環境 |
| 網頁格式跑掉或按鈕沒反應 | 瀏覽器按 Ctrl+F5 強制重新整理 |
| 執行 `start.ps1` 被擋（執行原則） | 只對這個視窗放行：`Set-ExecutionPolicy -Scope Process Bypass`，不要改全機設定 |

## 8. 注意事項

- 不要把 Broker 改成對外（0.0.0.0）或開防火牆；不要填入真實 LINE、氣象署金鑰。
- 不要上傳 `data/simulated/output`、資料庫、CSV 或截圖到 GitHub（`.gitignore` 已排除）。
- 模擬裝置只會回「成功」，逾時、拒絕、離線等異常畫面要等實機或之後的情境模擬才會出現。
- 實機或 D runner 接上後要停用「C 模擬裝置」分頁（第 6.1 節 `--no-sim-device`），正式主題 `guava/esp01/` 目前尚未開通（見 [docs/mqtt-v1.md](../docs/mqtt-v1.md)）。

改流程或畫面的方法見 [node-red/README.md](README.md)。
