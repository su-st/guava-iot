# C 平台與 D 通知交接

匯入 flows.json 一次。platform.json 和 notify/subflow.json 是兩份來源，不要再一起匯入。C 將 D 的陣列放前、平台陣列接後匯出最終版，tests/platform/import.cjs 比對三檔及實際載入。按 Inject 第一次 Debug 回 MOCK_ONLY，重複同一事件階段無新結果。去重僅限本次執行。無網路節點。

C 後續 MQTT 入口把 topic、原始 bytes、retained 和可信接收時間交給 contracts.v1.validate.Receiver.accept。範例 storage/demo.py 的 store 只覆蓋模擬資料，需同一連線交易，正式不得使用此表。六種 JSON 共用 messages，samples、event_steps 為查詢視圖。CSV body 保存完整 JSON。Dashboard 輸入為通過驗證的訊息與歷史查詢，輸出 command，需顯示 ack 與 lamp_feedback 的差異。

TODO C 依 T01、13、14、25 驗收真 Broker、持久化命令和歷史、日照及節能頁。TODO D 依 T10、11、24、28 將已驗證 event 轉通知，回傳 event_id、phase、收件別名、送出狀態及時間；正式流程需唯一鍵交易、重試及手機證據。現有 Debug 只供模擬。
