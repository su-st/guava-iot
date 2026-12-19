# C 平台與 D 通知交接

匯入 flows.json 一次。platform.json 和 notify/subflow.json 是兩份來源，不要再一起匯入。C 將 D 的陣列放前、平台陣列接後匯出最終版，tests/platform/import.cjs 比對三檔及實際載入。按 Inject 第一次 Debug 回 MOCK_ONLY，重複同一事件階段無新結果。去重僅限本次執行。無網路節點。

C 後續 MQTT 入口把 topic、原始 bytes、retained 和可信接收時間交給 contracts.v1.validate.Receiver.accept。範例 storage/demo.py 的 store 只覆蓋模擬資料，需同一連線交易，正式不得使用此表。六種 JSON 共用 messages，samples、event_steps 為查詢視圖。CSV body 保存完整 JSON。Dashboard 輸入為通過驗證的訊息與歷史查詢，輸出 command，需顯示 ack 與 lamp_feedback 的差異。

TODO C 依 T01、13、14、25 驗收真 Broker、持久化命令和歷史、日照及節能頁。TODO D 依 T10、11、24、28 將已驗證 event 轉通知，回傳 event_id、phase、收件別名、送出狀態及時間；正式流程需唯一鍵交易、重試及手機證據。現有 Debug 只供模擬。

## C MQTT 入庫（c/platform）

分頁「C MQTT 入庫」：mqtt in 訂閱 `guava/sim/esp01/#`（QoS 1、Buffer）→ 封裝入庫行 → daemon 常駐執行 `storage/ingest.py` → 分流結果（入庫成功／拒收）。ingest.py 以 `contracts.v1.validate.Receiver` 驗證，單一交易寫入 `data/simulated/output/platform.sqlite`；拒收封包記入 rejects 表，不往下游送。完全相同的原文重送（QoS 1）回 `stored:false`，不交給 Receiver，避免事件與命令被誤判為 revision／duplicate。

需求：本機 Mosquitto 2.x（預設只聽 127.0.0.1:1883）、`.venv/nr` 另裝 `node-red-node-daemon@0.6.0`、`@flowfuse/node-red-dashboard@1.41.0`：

```powershell
npm.cmd install --prefix .venv/nr --no-audit --no-fund --ignore-scripts node-red-node-daemon@0.6.0 @flowfuse/node-red-dashboard@1.41.0
.\node-red\start.ps1   # 只聽 127.0.0.1:1880，以 flows.json 副本執行
```

改流程：編修 platform.json 後執行 `.venv\Scripts\python.exe node-red/merge.py` 重產 flows.json（D 子流程在前），再跑 import.cjs。import.cjs 的測試副本關閉 Broker 自動連線、入庫寫暫存資料庫，維持離線。

## C Dashboard 與模擬裝置

Dashboard 2.0 網址 http://127.0.0.1:1880/dashboard （只在本機）。左側固定側欄六頁，右上主題鈕切換跟隨系統／淺色／深色（存在瀏覽器）。設計規範見 `ui/DESIGN_SYSTEM.md`。

| 頁 | 內容 |
|---|---|
| 總覽 | 第一層狀態列（燈具實際狀態只看燈旁回饋、控制策略五種、裝置連線、資料有效性）、環境感測、燈具控制、最近 5 筆紀錄 |
| 環境監控 | 六項數值（缺值顯示未知，照度無模型顯示不提供）、逐來源健康 |
| 燈具控制 | 四步：要求送出 → ACK → 燈旁回饋 → 結果判定；命令紀錄 10 筆與判定規則。30 秒無回應判逾時，不自動反向操作；遲到 ACK 只更新原單 |
| 日照排程 | 最新 schedule 的版本、來源、期限、三日日出日落、日落校正；未收到顯示空狀態 |
| 歷史紀錄 | 本次啟動後記憶體紀錄 50 筆，依類型篩選（重啟清空） |
| 設備診斷 | MQTT 連線、入庫程式、裝置、寫入筆數、拒收（中文原因＋代碼）、裝置時鐘 |

即時執行時 ingest.py 用 `--clock real` 依本機時間驗證；單元測試仍用 simulation.json 固定時間。

改畫面：編修 `ui/build_ui.py`，執行 `.venv\Scripts\python.exe node-red/ui/build_ui.py`（改寫 platform.json 的 C Dashboard 與模擬裝置節點，重複執行結果相同），再跑 merge.py 與 import.cjs。

分頁「C 模擬裝置」是無硬體時的展示用 ESP32：每 10 秒 telemetry、上線 status，收到 command 回 ACCEPTED 再 APPLIED。只用 guava/sim/esp01/*，資料標 simulation，畫面標「模擬資料，非實測」。實機接上後停用此分頁。command_seq 以毫秒時間遞增，重啟後仍大於舊值。平台與模擬裝置共用同一 Broker 連線，兩個重疊訂閱會讓命令到兩次，模擬裝置前的「命令去重」依 command_id 只處理一次。

TODO C（輸入／輸出／通過條件）：
- 入庫成功的 event 接 D 子流程，取代測試路由；通過：import.cjs 驗證 event 經子流程得到 MOCK_ONLY。
- 歷史紀錄頁改查 SQLite（依時間範圍）並匯出 CSV；通過：匯出檔與資料庫筆數一致。
- 節能估算（T14）與異常通知區；實測模式的可信時間來源。
- 「入庫成功」「狀態節點」以跨分頁連線接平台狀態函式，之後可改用 link 節點便於閱讀。
