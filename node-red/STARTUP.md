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

一次只開一個裝置：停用 C 模擬 ESP32，boot 只從可信設定檔讀取，載入 D 新版通知子流程。仍只用 `guava/sim/esp01/`、隔離資料庫、模擬通知。聯測站跟第 2 節的模擬展示是兩個獨立站台，互不影響。

1. 與 D 約定這次的裝置 boot、主機 boot，寫進本機設定檔（git 已忽略，不要提交）：
   ```powershell
   '{"device_boot": "<D 給的裝置 boot>", "host_boot": "<約定的主機 boot>"}' | Set-Content -Encoding utf8 data/simulated/output/boot-lab.json
   ```
2. 組出聯測站（網頁 1881、Broker 1884；1880／1883 保留給模擬展示，工具會拒用）：
   ```powershell
   .\.venv\Scripts\python.exe node-red/merge.py --d-build ../guava-iot-d-review/node-red/notify/build.cjs --boot <裝置 boot> --out .venv/joint.json
   .\.venv\Scripts\python.exe node-red/ui/make_site.py --name joint --ui-port 1881 --broker-port 1884 --title 聯測 --src .venv/joint.json
   .\.venv\Scripts\python.exe node-red/ui/build_ui.py .venv/nr-joint/flows.json --db data/simulated/output/joint.sqlite --boot-file data/simulated/output/boot-lab.json --no-sim-device
   ```
   不用 D 新版子流程時，第一行省略、第二行拿掉 `--src`。
3. 啟動 Broker（本機測試用 `mosquitto -p 1884`；ESP32 要連時用第 6.2 節設定）與聯測站，開 http://127.0.0.1:1881/dashboard ：
   ```powershell
   node .venv\nr\node_modules\node-red\red.js --userDir .venv\nr-joint --settings .venv\nr-joint\settings.js
   ```
   總覽會顯示「資料標記為 simulation，來自聯測裝置（C 模擬裝置已停用），不能當實測結果」。
4. D 重開裝置（換代）時：改 `boot-lab.json`，入庫程式收到下一筆訊息就換代（清即時狀態、舊命令作廢、舊開機 ACK 拒收）。通知子流程的 boot 是建置時帶入，需重做第 2 步並重啟聯測站。

判定規則：ACK、裝置動作、燈旁光學確認分開顯示；已受理不會 30 秒變逾時，180 秒內沒有同命令確認事件或 ACK 之後新鮮一致的回饋才判「未確認」。較舊 seq、已結束命令的 ACK 只歸檔。

## 6.2 讓區網內的 ESP32 連 Broker（組長 2026-12-20 同意，限本次聯測）

AGENTS.md 禁止調防火牆與自行部署；su-st 同意本次例外：只限我們能管理的私人區網，不開公用網路或網際網路、不做正式部署，聯測結束即關閉。不改 Mosquitto 服務（1883 照舊只聽本機），另開一個程序：

- 本機監聽器 `127.0.0.1:1884`：給 Node-RED 聯測站，免帳密，外部連不到。
- 區網監聽器 `<本機區網 IP>:1884`：給 ESP32，關閉匿名、要帳號密碼，帳號只能讀寫自己的 topic。

1. 建帳號密碼與權限檔，放在 `config/`（整個資料夾除範本外都被 git 忽略）。密碼私下傳給 D，不要貼到群組或 GitHub：
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto_passwd.exe" -c config\mosquitto-joint.passwd esp32
   "user esp32`ntopic readwrite guava/sim/esp01/#`ntopic readwrite guava/esp01/#" | Set-Content -Encoding ascii config\mosquitto-joint.acl
   ```
2. `config\mosquitto-joint.conf`（`<本機區網 IP>` 用 `ipconfig` 查；不要用 0.0.0.0）：
   ```text
   per_listener_settings true
   listener 1884 127.0.0.1
   allow_anonymous true
   listener 1884 <本機區網 IP>
   allow_anonymous false
   password_file config/mosquitto-joint.passwd
   acl_file config/mosquitto-joint.acl
   persistence false
   ```
3. 在專案根目錄啟動，關閉視窗即停止：
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto.exe" -c config\mosquitto-joint.conf -v
   ```
4. 防火牆：**用位址限定，不要只選「私人」設定檔**。Windows 的「私人」常包含 VPN（Radmin、Tailscale 等），只選設定檔會把 1884 開給 VPN 上的陌生人；反過來自家路由器也可能被歸為「公用」。先確認這個區網是我們能管理的（自家或組員的路由器，不是校園／公用 Wi-Fi），再以系統管理員執行：
   ```powershell
   New-NetFirewallRule -DisplayName "guava-joint-mqtt-1884" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 1884 `
     -LocalAddress <本機區網 IP> -RemoteAddress LocalSubnet -Program "C:\Program Files\mosquitto\mosquitto.exe"
   ```
   聯測結束：關掉第 3 步的視窗，再刪規則並確認已無監聽：
   ```powershell
   Remove-NetFirewallRule -DisplayName "guava-joint-mqtt-1884"
   netstat -ano | findstr ":1884"
   ```
5. 給 A（板子端）與 D（板上程式）的連線資訊：主機 `<本機區網 IP>`、Port `1884`、帳號 `esp32`、密碼另傳、MQTT 3.1.1；topic 根：軟體聯測 `guava/sim/esp01/`，實測 `guava/esp01/`。

### 6.2.1 ESP32 不在 C 這邊：經板子端電腦（A）與 Radmin VPN 轉接

板子端完整步驟（給 A 照做）：[JOINT_BOARD.md](JOINT_BOARD.md)。

實板由 A 保管與測試（AGENTS.md），板上程式由 D 負責。ESP32 只能連當地 Wi-Fi，無法加入 Radmin。路徑：ESP32 →（A 端 Wi-Fi）→ A 電腦的 Mosquitto →（Radmin，帳密）→ C 的 1884 → Node-RED。

Radmin：C 建立有密碼的私人網路（不要用公開網路），網路名稱與密碼私下給 A；A 加入後在清單右鍵 Ping 確認互通，並把 A 的 26.x IP 告訴 C。

C 端（照上面 1–3 步，差別如下）：
- `<本機區網 IP>` 改用 C 的 Radmin IP（`ipconfig` 看「Radmin VPN」介面，26.x.x.x）。
- 防火牆只放行 A 的 Radmin IP 一個位址（同一 Radmin 網路的其他人連不進來）：
  ```powershell
  New-NetFirewallRule -DisplayName "guava-joint-mqtt-1884" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 1884 `
    -LocalAddress <C 的 Radmin IP> -RemoteAddress <A 的 Radmin IP> -Program "C:\Program Files\mosquitto\mosquitto.exe"
  ```

板子端 A（A 電腦安裝 Mosquitto，設定檔加一段轉接，D 協助；密碼由 C 私下給，不進 GitHub）：
```text
connection guava-c
address <C 的 Radmin IP>:1884
remote_username esp32
remote_password <C 私下給的密碼>
remote_clientid guava-bridge-a
bridge_protocol_version mqttv311
try_private true
cleansession true
topic guava/esp01/# both 1
topic guava/sim/esp01/# both 1
```
ESP32 的 Broker 位址填 A 電腦的 Wi-Fi 區網 IP。只轉這兩組 topic，其他 topic 不會送到 C。

驗證過（以 127.0.0.2 代替區網／Radmin IP，未對外開放）：匿名與錯誤密碼都被拒；ESP32 帳號發到其他 topic 會被丟棄；網頁開燈 → 命令 → ACK → 燈旁光學確認 → 成功（`evidence/C/d1222/10_聯測站帳密連線_開燈成功.png`）；6.2.1 轉接以兩個本機 Broker 模擬板子端／C 兩端：板子端遙測與狀態送達 C、C 的命令回到板子端、其他 topic 不轉。

## 6.3 實測模式（等 D 在契約補上 measured）

2026-12-20 組內決定：模擬 `guava/sim/esp01/`、重播 `guava/replay/esp01/`、實測 `guava/esp01/`，實測標 `data_source: measured`，維持 MQTT v1.1 欄位。資料另存 `data/measured/`（git 忽略），不與模擬混用：

```powershell
.\.venv\Scripts\python.exe node-red/ui/make_site.py --name measured --ui-port 1882 --broker-port 1884 --title 實測
.\.venv\Scripts\python.exe node-red/ui/build_ui.py .venv/nr-measured/flows.json --source measured --boot-file data/measured/boot.json
```

- 實測模式強制停用 C 模擬裝置、資料庫預設 `data/measured/platform.sqlite`；資料庫放錯資料夾、用 `guava/sim/`、缺 boot 設定都會直接拒絕建置。
- 實測 topic 預設 `guava/esp01/`，不用再指定 `--topic-root`。
- 資料庫建立時就鎖定來源：實測庫只收 `measured`、模擬庫只收 `simulation`；拿模擬庫跑實測（或反過來）入庫程式會拒絕啟動。
- D 補齊契約前，`Receiver.topic()` 只定義 simulation 與 replay，入庫程式啟動會回報 `source_unsupported` 並拒收全部訊息（不自行補 topic、不放寬驗證）。D 推送 `d/board` 後用新版契約重跑測試，平台程式不用改。

## 6.4 備案：模擬展示

聯測或實測不順時，關掉聯測站，照第 2 節執行 `.\node-red\start.ps1`（1880／1883、C 模擬裝置、`data/simulated/output/platform.sqlite`）。聯測工具不會改 `node-red/flows.json`、`start.ps1` 或它的資料庫。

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

- 不要把 Broker 改成對外（0.0.0.0）或開防火牆；區網聯測只照第 6.2 節、經組長同意後做。不要填入真實 LINE、氣象署金鑰。
- 不要上傳 `data/simulated/output`、資料庫、CSV 或截圖到 GitHub（`.gitignore` 已排除）。
- 模擬裝置只會回「成功」，逾時、拒絕、離線等異常畫面要等實機或之後的情境模擬才會出現。
- 實機或 D runner 接上後要停用「C 模擬裝置」分頁（第 6.1 節 `--no-sim-device`）。正式主題 `guava/esp01/` 目前尚未開通（見 [docs/mqtt-v1.md](../docs/mqtt-v1.md)），實測模式見第 6.3 節。

改流程或畫面的方法見 [node-red/README.md](README.md)。
