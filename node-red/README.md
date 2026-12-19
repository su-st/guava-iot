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

TODO C：入庫成功的 event 接 D 子流程（取代測試路由）、Dashboard 2.0 頁面、命令持久化 command_seq、實測模式改用可信接收時間。
