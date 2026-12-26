# MQTT v1.1｜共同契約

### 12/20 R5 整秒語義補充（欄位及版本不變）

保留原始三日平均 offset_min，不預先截斷或改寫。以二進位雙精度求 x = offset_min × 60，若與最近整數相距不超過 10⁻⁹ 秒，先消除該浮點尾差；再一律取數學 ceil(x)。只將結果加到目標日 CWA 日落整秒，不先與大數值 epoch 相加。+1/3 秒得 1，−1/3 秒得 0，−1.2 秒得 −1。predicted_dark 必須逐秒完全相符。時間字串本身仍拒絕非零小數秒。這項精度僅用於浮點尾差，不能容許預測早一秒或晚一秒。

令 ready = predicted_dark + dark_s。predicted_ready 取正常來源日落與 ready 較晚者，s1_ready 取官方日落與 ready 較晚者。跨日依 +08:00 日期進位，不變更目標夜鍵或截回當日。截止當秒及之後不可用。R3 仍需有效夜窗及連續低光，S1、S2 只比較。請 B 同步上述生成方式；生產者仍可拒絕不適用的跨日訓練資料。

變更紀錄：v1.0 草稿 → v1.1 整組同步升版。修正 day 空物件、時間、租期、事件、健康及 lux 條件，新增分離來源與 S1 預測。因舊稿未部署且新增必填欄位，v1.0 封包不相容。後續破壞性變更升主版。以 [Schema](../contracts/v1/messages.schema.json) 為唯一結構定義，[正常封包](../contracts/v1/examples/valid/) 與 [分層反例](../contracts/v1/examples/invalid/) 直接供測試。

### 第四階段第四批｜組長核准 measured 路由

沿用 v1.1 Schema。新增 Receiver 路由及部署語義，原模擬與重播根目錄不變。[六種合成反覆測試範例](../contracts/v1/examples/measured/) 僅供離線記憶體與臨時 SQLite，嚴禁發布至正式 Broker 或作為量測引用。下表範例大小沿用模擬檔。

- 只接受完全一致的根目錄、尾碼、kind、data_source、esp01 與預先配置的 site_id。C 3f2fb94 沿用 sim-site 站名，板端配合使用同一識別字，來源判定以可信設定、路由及封包共同核驗。這不是田區識別核定。不同來源使用不同程序、帳號、資料庫、命令帳本和通知狀態。
- C 先以 real 時鐘、可信 boot 檔啟動。device_boot 自當次序列埠帶外交接，host_boot 由 C 預先提供，兩者須不同，禁止沿用模擬開機值。Receiver.topic 可在啟動探測路由，accept 才核驗身分。啟動器必須阻擋缺檔、錯值與未核設定。命令與事件 retain 必須明確為 false。命令有接收期限及租期，重送只可重回原 ACK。歷史事件可補送，按事件 ID 與修訂處理，不以到達時間判為新異常。
- measured 排程 source 依三日內存在的有效來源為 FIELD、CWA 或 FIELD+CWA。拒絕 SIMULATION、模擬或重播配置版本前綴 sim-、replay-。板端僅接受本機核准的 config_version 及本原型 BRIGHTER_LOW、12 bit 範圍，未核准則拒用。來源字串無法證明資料真實，須由 C 分離發布權、B/D 複核資料與設定，禁止直接重標合成資料。
- 實測站僅使用私人網路的 1884，模擬維持 1883。LWT 為保留 status，裝置訂閱兩種下行均確認 QoS 1 後才配送命令。設備可發布 telemetry、status、event、ack，只可讀 command、schedule。排程與命令發布權分開授予指定帳號。D 的通知模組現階段只處理模擬且不會發送正式 LINE。

## 路由與規模

以 MQTT 3.1.1、UTF-8 緊湊 JSON 計。實測 measured 僅 guava/esp01/，模擬 guava/sim/esp01/，重播 guava/replay/esp01/。下表數字為 bytes。使用者層上限依 [驗證器](../contracts/v1/validate.py)，含額外空白的實際收到長度也計入。

|尾碼與範例|方向|QoS／保留|本版範例|上限|
|---|---|---|---:|---:|
|[telemetry](../contracts/v1/examples/valid/telemetry.json)|板→C|0／否|1021|2048|
|[event](../contracts/v1/examples/valid/event.json)|板→C|1／否|776|4096|
|[status](../contracts/v1/examples/valid/status.json)|板→C|1／是|324|1024|
|[schedule](../contracts/v1/examples/valid/schedule.json)|C→板|1／是|1752|4096|
|[command](../contracts/v1/examples/valid/command.json)|C→板|1／否|359|1024|
|[ack](../contracts/v1/examples/valid/ack.json)|板→C|1／否|307|1024|

以 topic 最長 64 bytes、QoS 1 的 PUBLISH 計，固定首位元組 1、剩餘長度 2、topic 長度 2、topic 64、識別碼 2、內容 4096，共 4167 bytes。候選收發緩衝各 4608，不能用 4096 當完整封包。測試含 800 個中文字的事件及超限拒收。排程限昨日至明日三筆。超限拒收、記大小及原因、保留有效舊快取，不截斷 JSON。分段消息依總長、偏移及連線識別核對，組完才解析。連線中斷即丟棄半包。

優先試 [ESP-MQTT](https://docs.espressif.com/projects/esp-mqtt/en/latest/) 的 QoS 0/1 發布與訂閱及 enqueue，與 Node-RED MQTT 節點設定相同協定、topic 與 QoS；尚未選定 Arduino core 搭配版本。僅能發 QoS 0 的方案不符合事件要求。配置 outbox 上限與事件優先序，離線退避加抖動、降採樣遙測、單一待處理排程，控制迴圈不等網路。QoS 1 仍可能重送，業務層按鍵去重。命令不 retained、不離線排隊，清潔工作階段，ACK 按 command_id 歸檔。

RAM 初估收發共 9216、組包 4096、解析工作區暫抓 16384、待送佇列暫抓 8192，共 37888 bytes，未含 Wi-Fi、任務堆疊、MQTT 內部物件與額外字串。這是壓測預算，沒有板端可用量測。解析記憶體依鍵數、巢狀、複製及函式庫變動，逐欄抽取、限制深度、重用工作區。D 須測最壞內容與斷線重送前後最低自由 heap、最大連續塊及堆疊餘量，記錄解析失敗、重連延遲與採樣缺口，再決定函式庫及實際容量。

## 接收順序

1. 收包端先按 topic 與原始長度限流。Draft 2020-12 必須啟用 FormatChecker。驗證 kind、型別、列舉、必填、time_valid 雙向條件、每日雙來源有效或空、差值可用性、健康旗標與通道讀值、lux 有效組合、ON/OFF 租期、AUTO 空租期、事件修訂及恢復。ambient_lux 永遠 null，模型失效時估值及版本與參考皆空。UNKNOWN 不代表關燈。
2. Receiver.accept 接收原始 bytes、topic、當前可信時間及 retained。用外部設定核對裝置、場域、環境與 host/device boot，核對日期連續、有效期限、日出先於日落、分鐘差、來源日、門檻及版本。日資料 calc_source=FIELD、cwa_source=A-B0062-001，對應無效時時間和來源均 null。官方更新失敗但快取仍有效，另記更新失敗事件。R5 的 calibration_source 固定 CWA，normal_source 可為 FIELD、CWA、NONE，S1 獨立 s1_ready。公式見架構 §3。
3. 控制命令以 timestamp 為發送時刻，expires_at 為最後接收界線，lease_until 為手動終點。重複 ID／過舊序列不得再執行。事件修訂遞增，恢復需有有效時間、原始起點與原 ID，無可信起點的跨失時案件留待人工核對。可從修訂 2 開始收到快照，缺少前版另記缺口。接收器只保留本次程序狀態。TODO D 正式持久化、舊 ACK 重回、真實會話驗證及 ACL。模擬器只可用模擬路由。
4. Node-RED 測試 Inject 只示範事件路由及去重，未接正式驗證器。C 接入前須完成入庫交易與驗證、保留接收時間和原始樣本。網頁只能提出命令，等待 ACK 和獨立回饋。D 只接收核驗後事件，回傳通知狀態，模擬永遠 MOCK_ONLY。正式不得沿用記憶體去重。
