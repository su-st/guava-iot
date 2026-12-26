# C 平台與 D 通知交接

匯入 flows.json 一次。platform.json 和 notify/subflow.json 是兩份來源，不要再一起匯入。C 將 D 的陣列放前、平台陣列接後匯出最終版，tests/platform/import.cjs 比對三檔及實際載入。按 Inject 第一次 Debug 回 MOCK_ONLY，重複同一事件階段無新結果。去重僅限本次執行。無網路節點。

C 後續 MQTT 入口把 topic、原始 bytes、retained 和可信接收時間交給 contracts.v1.validate.Receiver.accept。範例 storage/demo.py 的 store 只覆蓋模擬資料，需同一連線交易，正式不得使用此表。六種 JSON 共用 messages，samples、event_steps 為查詢視圖。CSV body 保存完整 JSON。Dashboard 輸入為通過驗證的訊息與歷史查詢，輸出 command，需顯示 ack 與 lamp_feedback 的差異。

TODO C 依 T01、13、14、25 驗收真 Broker、持久化命令和歷史、日照及節能頁。TODO D 依 T10、11、24、28 將已驗證 event 轉通知，回傳 event_id、phase、收件別名、送出狀態及時間；正式流程需唯一鍵交易、重試及手機證據。現有 Debug 只供模擬。

## 實測站流程 flows.measured.json（12/24 使用版）

`flows.json` 是模擬展示；`flows.measured.json` 是 12/24 接實板時用的流程，含 v3 網頁（`ui/v3.html`，網址後面加 `/v3`）和 D 的新版 LINE 文字（`notify/policy.cjs`）。兩份不要同時匯入。

公開版和當天站台只差四處：開機編號換成全 0 的假值、Broker 位址寫 localhost、手動燈控上鎖、不含任何帳密。LINE 權杖與收件者只從環境變數讀，沒設定就不會發送。

要實際使用請照 [STARTUP.md](STARTUP.md) 6.3 節建站，再執行：

```powershell
.venv\Scripts\python.exe node-red/ui/v3_site.py --site .venv\nr-measured --line-dir node-red/notify
```

## C MQTT 入庫（c/platform）

分頁「C MQTT 入庫」：mqtt in 訂閱 `guava/sim/esp01/#`（QoS 1、Buffer）→ 封裝入庫行 → daemon 常駐執行 `storage/ingest.py` → 分流結果（入庫成功／拒收）。ingest.py 以 `contracts.v1.validate.Receiver` 驗證，單一交易寫入 `data/simulated/output/platform.sqlite`；拒收封包記入 rejects 表，不往下游送。完全相同的原文重送（QoS 1）回 `stored:false`，不交給 Receiver，避免事件與命令被誤判為 revision／duplicate。

需求：本機 Mosquitto 2.x（預設只聽 127.0.0.1:1883）、`.venv/nr` 另裝 `node-red-node-daemon@0.6.0`、`@flowfuse/node-red-dashboard@1.41.0`：

```powershell
npm.cmd install --prefix .venv/nr --no-audit --no-fund --ignore-scripts node-red-node-daemon@0.6.0 @flowfuse/node-red-dashboard@1.41.0
.\node-red\start.ps1   # 只聽 127.0.0.1:1880，以 flows.json 副本執行
```

改流程：編修 platform.json 後執行 `.venv\Scripts\python.exe node-red/merge.py` 重產 flows.json（D 子流程在前），再跑 import.cjs。import.cjs 的測試副本關閉 Broker 自動連線、入庫寫暫存資料庫，維持離線。

## C Dashboard 與模擬裝置

啟動、頁面說明、示範流程與常見問題見 [STARTUP.md](STARTUP.md)。

Dashboard 2.0 網址 http://127.0.0.1:1880/dashboard （只在本機）。左側固定側欄七頁，右上主題鈕切換跟隨系統／淺色／深色（存在瀏覽器）。設計規範見 `ui/DESIGN_SYSTEM.md`。

| 頁 | 內容 |
|---|---|
| 總覽 | 第一層狀態列（燈具實際狀態只看燈旁回饋、控制策略五種、裝置連線、資料有效性）、環境感測、燈具控制、最近 5 筆紀錄 |
| 環境監控 | 六項數值（環境光顯示相對亮度 %，下方附原始 ADC；缺值顯示未知，照度無模型顯示不提供）、逐來源健康 |
| 燈具控制 | 四步：要求送出 → ACK → 燈旁回饋 → 結果判定；命令紀錄 10 筆與判定規則。30 秒無回應判逾時，不自動反向操作；遲到 ACK 只更新原單 |
| 日照排程 | 最新 schedule 的版本、來源、期限、三日日出日落、日落校正；未收到顯示空狀態 |
| 歷史紀錄 | 資料庫查詢（類型、台灣時間範圍、最多 100／500／2000 筆，含拒收）與 CSV 下載；燈具事件與手動操作（含觸發原因）；下方為本次啟動後記憶體紀錄 50 筆 |
| 節能估算（T14） | 每夜 18:00–06:00 比較 12 h：確認亮／確認滅／未知／失聯／命令要求亮（另列）、判定（可比較、有缺口、進行中、無資料）、節省 kWh；每日累計依本地午夜切分 |
| 設備診斷 | MQTT 連線、入庫程式、裝置、寫入筆數、拒收（中文原因＋代碼）、通知子流程（D）、裝置時鐘 |

即時執行時 ingest.py 用 `--clock real` 依本機時間驗證；單元測試仍用 simulation.json 固定時間。

歷史查詢：模板 → 「查詢參數白名單」→ exec 執行 `storage/query.py --q <base64>`（`mode=ro` 唯讀開資料庫，再驗證一次參數）→ 結果回同一模板。CSV 由瀏覽器產生，欄位同 demo.py 的 messages.csv（device, boot, kind, seq, occurred, received, body），加 UTF-8 BOM 讓 Excel 正確顯示中文；拒收沒有原文，不放進 CSV。命令列交 B 的檔案：

```powershell
.venv\Scripts\python.exe node-red/storage/query.py --csv data/simulated/output/messages.csv --kind telemetry --since 2026-12-19T17:00 --until 2026-12-19T18:00
```

節能估算（`storage/energy.py`，唯讀）：開燈只計燈旁回饋確認 ON；樣本間隔超過 60 秒（`--max-gap-s`，D 的 policy `max_gap_s` 核定後改用該值）算失聯；未知與失聯都不當關燈。節省 kWh = 功率 W ×（12 − 確認亮小時）÷ 1000，有缺口列「未知全亮～未知全滅」範圍，當夜未結束或無資料不比較。功率只讀 Node-RED 程序的環境變數 `LAMP_POWER_W`（`config/platform.env`，依 A 的綠光配置）；沒有就只列時數，畫面可輸入假設功率並標示「假設」。B 核對用：

```powershell
.venv\Scripts\python.exe node-red/storage/energy.py --end 2026-12-19 --days 7 --csv data/simulated/output/nights.csv
```

事件通知：分流「入庫成功」→「已驗證事件交 D」（只放行 kind=event 且 stored=true，QoS 1 重送不再通知）→ D 子流程實例（沿用子流程定義 `a124000000000003`，不改 D 的節點）→「通知結果」→ 平台狀態。目前 D 回 `MOCK_ONLY`，不送 LINE。

改畫面：編修 `ui/build_ui.py`，執行 `.venv\Scripts\python.exe node-red/ui/build_ui.py`（可加目標檔與 `--db`，測試站用；預設改寫 platform.json 的 C Dashboard 與模擬裝置節點，重複執行結果相同），再跑 merge.py 與 import.cjs。

相對亮度：0% 為排程門檻有效範圍的最暗端、100% 為最亮端；`BRIGHTER_LOW` 先以上下限之和減讀值，與 D 裝置相同。不是照度（lx）。沒收到排程、門檻版本與裝置不同、感測器不是有效、讀值超出範圍時不給數字。資料庫與 CSV 仍存原始 ADC。

手動開燈租期用 `build_ui.py --manual-on-seconds <秒>`（30～590，照 D 的 `manual_max_s`；實測加 `--allow-command` 時必填，模擬預設 300），關燈固定 600 秒。拒絕與觸發原因的中文集中在 `reasons.json`，網頁與 query.py 共用。

模擬情境：Node-RED 編輯器「C 模擬裝置」分頁有夜間正常、白天、環境光拔線、異常重置鎖定、未開放手動開燈五個按鈕，可看拒絕與備援畫面；另在啟動時送一份模擬排程。

分頁「C 模擬裝置」是無硬體時的展示用 ESP32：每 10 秒 telemetry、上線 status，收到 command 回 ACCEPTED 再 APPLIED。只用 guava/sim/esp01/*，資料標 simulation，畫面標「模擬資料，非實測」。實機接上後停用此分頁。command_seq 以毫秒時間遞增，重啟後仍大於舊值。平台與模擬裝置共用同一 Broker 連線，兩個重疊訂閱會讓命令到兩次，模擬裝置前的「命令去重」依 command_id 只處理一次。

TODO C（輸入／輸出／通過條件）：
- 通知狀態入庫（C，待 D 定義回傳欄位）：輸入 D 回傳的 event_id、phase、收件別名、送出狀態及時間，寫入 notifications 表；通過：同一事件階段只一筆、重試鍵唯一。
- 正式儲存（C，依 D 開通正式 topic 與 measured 契約後）：輸入 guava/esp01/* 實測訊息，輸出獨立正式資料庫；通過：simulation 與 measured 分庫、T25 缺值不補造。
- 綠光功率（A 提供、C 設定）：輸入 A 核定的綠光配置功率，寫入 config/platform.env 的 LAMP_POWER_W；通過：節能頁顯示「設定值」且 kWh 可由 nights.csv 手算核對。
- 異常通知區；實測模式的可信時間來源。
- 「入庫成功」「狀態節點」以跨分頁連線接平台狀態函式，之後可改用 link 節點便於閱讀。
