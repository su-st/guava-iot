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
| 環境監控 | 六項感測值（環境光為相對亮度 % 並附原始 ADC，照度沒有驗證模型所以顯示「不提供」）、每個來源各自的健康狀態 | 各來源「有效」 |
| 燈具控制 | 手動開燈／關燈／返回自動；四步進度：送出 → 裝置回應（ACK）→ 燈旁光感確認 → 結果判定 | 按下後約 2 秒走到「成功」 |
| 日照排程 | 排程版本、來源、有效期限、三天日出日落、日落校正 | 模擬站啟動時會收到一份模擬排程；沒收到時顯示「尚未收到」 |
| 歷史紀錄 | 上方查資料庫（類型、時間範圍、筆數）並可下載 CSV；下方是這次啟動後的即時紀錄 | 查詢後列出筆數與內容 |
| 節能估算 | 每晚 18:00–06:00 的確認亮燈時數、失聯／未知時數、節省 kWh | 沒有完整一晚資料時顯示「無資料」或「尚未開始」，這是正常的 |
| 設備診斷 | MQTT、入庫程式、裝置、資料庫寫入、拒收、通知子流程、時鐘 | 各列綠色；拒收「無」 |

右上角按鈕切換主題：跟隨系統 → 淺色 → 深色（記在瀏覽器）。手機寬度時左側選單會收成左上角按鈕。

## 4. 示範流程（錄影約 3 分鐘）

1. **總覽**：說明最上排四格是「先看這裡」的狀態，黃色條代表目前是模擬資料。
2. **燈具控制**：按「手動關燈」，指著四步依序變綠，說明「按鈕只送出要求，燈是否真的滅以燈旁光感為準」。再按「返回自動」。
3. **環境監控**：說明照度不提供是因為沒有驗證過的換算模型，只顯示相對亮度 % 與原始 ADC，不顯示假的 lx。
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
2. 組出聯測站（網頁 1881、Broker 1885；1880／1883 保留給模擬展示，工具會拒用；1884 只給實測）：
   ```powershell
   .\.venv\Scripts\python.exe node-red/merge.py --d-build ../guava-iot-d-review/node-red/notify/build.cjs --boot <裝置 boot> --out .venv/joint.json
   .\.venv\Scripts\python.exe node-red/ui/make_site.py --name joint --ui-port 1881 --broker-port 1885 --title 聯測 --src .venv/joint.json
   .\.venv\Scripts\python.exe node-red/ui/build_ui.py .venv/nr-joint/flows.json --db data/simulated/output/joint.sqlite --boot-file data/simulated/output/boot-lab.json --no-sim-device
   ```
   不用 D 新版子流程時，第一行省略、第二行拿掉 `--src`。
3. 啟動 Broker（只在本機：`mosquitto -p 1885`；這是模擬聯測，不接實體 ESP32，實體裝置一律走第 6.2 節的 1884）與聯測站，開 http://127.0.0.1:1881/dashboard ：
   ```powershell
   node .venv\nr\node_modules\node-red\red.js --userDir .venv\nr-joint --settings .venv\nr-joint\settings.js
   ```
   總覽會顯示「資料標記為 simulation，來自聯測裝置（C 模擬裝置已停用），不能當實測結果」。
4. D 重開裝置（換代）時：改 `boot-lab.json`，入庫程式收到下一筆訊息就換代（清即時狀態、舊命令作廢、舊開機 ACK 拒收）。通知子流程的 boot 是建置時帶入，需重做第 2 步並重啟聯測站。

判定規則：ACK、裝置動作、燈旁光學確認分開顯示；已受理不會 30 秒變逾時，180 秒內沒有同命令確認事件或 ACK 之後新鮮一致的回饋才判「未確認」。較舊 seq、已結束命令的 ACK 只歸檔。

## 6.2 實測專用 Broker 1884（同一私人區網，ESP32 直接連 C）

組長同意的聯測例外：只限我們能管理的私人區網（自己的路由器或手機熱點；**不用校園／公用 Wi-Fi**），不開網際網路、不做正式部署，測完即關。1883（Windows 服務）照舊只給模擬展示，不改。

1884 是另開的獨立程序，設定由 `make_broker.py` 產生：

- 只收實測 topic `guava/esp01/`。設定裡沒有 `guava/sim/`、`guava/replay/`，模擬資料進不來。
- 所有監聽器都關閉匿名（本機 127.0.0.1 也要帳密）。
- 兩個帳號，最小權限：

  | 帳號 | 讀 | 寫 |
  |---|---|---|
  | `esp01-dev`（ESP32） | `command`、`schedule` | `telemetry`、`status`、`event`、`ack` |
  | `guava-platform`（Node-RED） | `telemetry`、`status`、`event`、`ack` | 預設無；`--allow-command` 才可寫 `command`，不開放 `schedule` |

1. 查本機在這個私人區網的 IPv4（`ipconfig`，Wi-Fi 介面），下文寫成 `<C 的區網 IP>`。工具只收 10.x、172.16–31.x、192.168.x，拒絕 0.0.0.0、VPN 與公網位址。
2. 產生設定。燈控未經組長確認前**不要**加 `--allow-command`：
   ```powershell
   .\.venv\Scripts\python.exe node-red/ui/make_broker.py --lan-ip <C 的區網 IP>
   ```
3. 自設兩組不同的密碼，不要與 VPN、Wi-Fi 密碼相同（`config/` 除範本外 git 忽略）。裝置密碼私下交給 D 燒錄設定，不貼群組或 GitHub：
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto_passwd.exe" -c config\mosquitto-measured.passwd esp01-dev
   & "C:\Program Files\mosquitto\mosquitto_passwd.exe" config\mosquitto-measured.passwd guava-platform
   ```
4. 啟動 Broker，關閉視窗即停止：
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto.exe" -c config\mosquitto-measured.conf -v
   ```
5. 防火牆用位址限定，不要只選「私人」設定檔（Windows 的「私人」常包含 VPN）。開「以系統管理員身分執行」的 PowerShell（開了不會自動設定，要自己跑下面的指令），在專案根目錄執行腳本：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\node-red\firewall-1884.ps1 -Ip <C 的區網 IP>
   ```
   腳本會檢查管理員權限、私網 IP、IP 在本機且不是 VPN 網卡、mosquitto.exe 存在、Broker 設定監聽同一 IP，刪舊規則後加新規則並讀回核對；不符就報錯停止。IP 換過就重跑（會自動換掉舊規則）。腳本等同下面這條手動指令：
   ```powershell
   New-NetFirewallRule -DisplayName "guava-measured-1884" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 1884 `
     -LocalAddress <C 的區網 IP> -RemoteAddress LocalSubnet -Program "C:\Program Files\mosquitto\mosquitto.exe"
   ```
6. 接板前先自我檢查，換一個視窗執行。前兩行都要顯示 `not authorised`，第三行要能連上：
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto_pub.exe" -h <C 的區網 IP> -p 1884 -t guava/esp01/telemetry -m x
   & "C:\Program Files\mosquitto\mosquitto_pub.exe" -h <C 的區網 IP> -p 1884 -u esp01-dev -P 錯的密碼 -t guava/esp01/telemetry -m x
   & "C:\Program Files\mosquitto\mosquitto_sub.exe" -h 127.0.0.1 -p 1884 -u guava-platform -P <平台密碼> -t "guava/esp01/#" -v -W 5
   ```
7. 給 D（ESP32 設定）：主機 `<C 的區網 IP>`、Port `1884`、帳號 `esp01-dev`、密碼另傳、MQTT 3.1.1、topic 根 `guava/esp01/`。不要把帳密寫進 URI。可信 boot 依第 6.3 節帶外交接。
8. 聯測結束：先關掉第 4 步的 Broker 視窗（關視窗即停止 Broker），再以系統管理員刪規則。**防火牆規則關視窗、重開機都不會消失，一定要刪**：
   ```powershell
   powershell -ExecutionPolicy Bypass -File .\node-red\firewall-1884.ps1 -Remove
   ```
   顯示「收尾完成」即可；若出現黃字「仍在監聽」代表 Broker 還沒關。等同手動：
   ```powershell
   Remove-NetFirewallRule -DisplayName "guava-measured-1884"
   netstat -ano | findstr ":1884"
   ```

驗證紀錄（2026-12-21，以 127.0.0.2 代替區網 IP，未對外開放）：匿名、錯誤密碼被拒；平台用萬用字元訂閱只收到裝置的遙測；裝置假發命令、sim topic、平台發命令與排程、平台偽造遙測都被 Broker 丟棄；`--allow-command` 後平台命令可送達裝置，排程仍擋。

### 6.2.1 VPN 轉接（暫停）

經 A 電腦與 Radmin VPN 轉接的方案暫停：組長要求先更換群組提供過的 VPN 密碼，並確認兩端設備權限後再啟用。以前的轉接設定同時轉送模擬與實測 topic，而且使用共用帳號，**不可照舊使用**。恢復時須另寫只轉 `guava/esp01/` 的設定並重新驗證。板子端說明見 [JOINT_BOARD.md](JOINT_BOARD.md)。

## 6.3 實測站（measured）

組內決定：模擬 `guava/sim/esp01/`、重播 `guava/replay/esp01/`、實測 `guava/esp01/`，實測標 `data_source: measured`，維持 MQTT v1.1 欄位。D 第四批（d/board 531f5d5）起契約已支援 measured；拿到新版契約後重跑全部測試，再開實測站。

1. 可信 boot：與 D 帶外約定裝置 boot（燒錄後序列印出）與主機 boot，寫進 `data/measured/boot.json`（git 忽略）。兩者不可相同，不可用模擬的 `sim-01`、`host-1`，也不可空白；否則入庫程式啟動即拒絕，不會先宣告就緒。檔案不見時拒收全部訊息，不沿用舊身分。
   ```powershell
   New-Item -ItemType Directory -Force data\measured | Out-Null
   '{"device_boot": "<D 給的裝置 boot>", "host_boot": "<約定的主機 boot>"}' | Set-Content -Encoding utf8 data\measured\boot.json
   ```
2. 組實測站（網頁 1882，Node-RED 用平台帳號連 1884；密碼只存在 `.venv/nr-measured/flows_cred.json`）：
   ```powershell
   .\.venv\Scripts\python.exe node-red/ui/make_site.py --name measured --ui-port 1882 --broker-port 1884 --title 實測 --broker-user guava-platform
   .\.venv\Scripts\python.exe node-red/ui/build_ui.py .venv/nr-measured/flows.json --source measured --boot-file data/measured/boot.json
   node .venv\nr\node_modules\node-red\red.js --userDir .venv\nr-measured --settings .venv\nr-measured\settings.js
   ```
   開 http://127.0.0.1:1882/dashboard 。
3. 實測站的保護：
   - 強制停用 C 模擬裝置。資料庫預設 `data/measured/platform.sqlite`；放錯資料夾、用 `guava/sim/`、缺 boot 設定都會拒絕建置。
   - 資料庫建立時鎖定來源，實測庫只收 `measured`。拿模擬庫跑實測（或反過來），入庫程式會拒絕啟動。
   - 燈控預設停用：按鈕灰掉，命令節點也直接丟棄。經組長同意後，`build_ui.py` 加 `--allow-command`，且 Broker 用 `make_broker.py --allow-command` 重產。
   - 設備診斷頁的「資料缺口（本次開機）」記錄裝置心跳回報過的 `OUTBOX_GAP`、`RECONCILE`，含首次與最近時間。這是本次開機期間曾發生的紀錄，不代表目前仍缺；LOCKED 不會蓋掉它，換代（boot 改變）才清除。
4. 入庫核對（唯讀）：
   ```powershell
   .\.venv\Scripts\python.exe -c "import sqlite3;c=sqlite3.connect('data/measured/platform.sqlite');print(c.execute(\"SELECT json_extract(body,'$.data_source'),kind,count(*) FROM messages GROUP BY 1,2\").fetchall());print(c.execute('SELECT reason,count(*) FROM rejects GROUP BY 1').fetchall())"
   ```
   只可出現 `measured`。正式實測庫不可匯入合成封包；練習用合成資料時，另用一個 `data/measured/` 底下的暫存檔名。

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
- 拒絕、環境光故障、鎖定的畫面可用編輯器「C 模擬裝置」分頁的情境按鈕叫出；逾時與離線仍要等實機。
- 實機或 D runner 接上後要停用「C 模擬裝置」分頁（第 6.1 節 `--no-sim-device`）。實測 topic `guava/esp01/` 只走第 6.2 節的 1884 Broker，實測站見第 6.3 節。

改流程或畫面的方法見 [node-red/README.md](README.md)。
