# D｜核心與整合

1. **職責**　核心與整合。桌面版已接入時間、排程、快取、候選重播與故障監控，實板交接見文末。
2. **需求**　R1～R8 整合，主責 R3、R4、R6、R7 與通知，詳見 [T 表](../test-plan.md)。
3. **可改路徑**　contracts、firmware/guava_controller 主程式及 src/core、node-red/notify、tests/contracts、tests/replay、tests/core、config/policy.example.json，以及自己的 evidence/D、ai-logs/D。
4. **邊界**　不得自行修改 v2.0、其他人目錄或核准設定。共用契約由 D 提版與全組同步，最終 flows.json 僅 C 匯出。
5. **工具**　Python 3.14、MSVC 2026 或 g++ 13、Node.js 24、Node-RED 4.1.20。先依 [README](../../README.md) 準備 .venv。
6. **啟動**　根目錄 PowerShell。若用 runner 先依 README 編譯，WSL 版本在 scenarios.py 後加 --wsl。

```powershell
$env:PYTHONPATH = "."
$py = ".\.venv\Scripts\python.exe"
& $py -m unittest discover -s tests/contracts -v
& $py tests/replay/scenarios.py
```

7. **模擬**　使用 contracts/v1/examples/valid 和 config/simulation.json，日期固定，不接正式環境。
8. **交接**　Input 接 A 樣本、已驗時鐘與排程、已去重命令，step 回 Decision 與故障變化。D 交 C 通知子流程。
9. **驗收**　使用合成時鐘及 Mock。T02～05、08～13、16、20～24、27、28 測 S0、斷網、保護與通知。
10. **交付**　交版本、控制紀錄、手機截圖和驗收表。每人另交個人 Word、PPT、AI 使用紀錄與心得，未實測明列。
11. **可交個人 AI 的指令**

> 我是 D，請讀 AGENTS.md、本指南與 v1.1 契約。只改第 3 項授權範圍。使用同一 step 擴充回歸案例，禁用真實輸出，避免為重播另寫判斷。 先列相依介面，再做單一小改動並執行第 6 項。回報實際結果、差異、限制與待人工驗收。不得推送或使用真實憑證。

## 控制核心修正版 2.1（專案內部版本，MQTT 維持 v1.1）

- 以臺灣日落日識別同一夜。兩個來源有效時取較早截止，單一來源時用該來源截止。同一晚已記錄的截止不因切換、失效或更新而延後，至下個有效夜晚才解除。一般因光線轉亮而關燈不會鎖整晚。
- 失時、排程中斷等保護狀態取消手動 ON，保留已接受的 OFF。有效 OFF 期間不能直接 ON，先送有效 AUTO 或等到期。恢復後以絕對時間和單調時間較早者為限。
- 初次可疑不開故障。確定失效後，可疑、恢復觀察或再失效均不解除。待連續足量的有效新樣本才發出一次 Ambient 清除訊號。無有效官方排程時維持保守關閉。
- A 須提供與單調時鐘同源的 sampled_ms，僅在診斷通過後回報 Valid。D 從設定載入 Policy.recovery_samples，未設或小於 2 時不自動解除。模擬值 3 僅用於測試。
- D 在板端整合時，須在安全狀態改變時保存 checkpoint，開機先驗證場域、版本及完整性，再以 restore 還原。未能驗證應保持禁止開燈。重啟不得沿用單調時間或手動 ON。此版只驗證記憶體內保存與還原，尚未接 ESP32 非揮發儲存、正式事件 ID、LINE 或實際燈具。

## 第三階段審查修正｜D01～D04

對應 v2.1 安全狀態與 MQTT v1.1，R3、R4、R6、R7 及 T05、T08～13、T16、T22、T27 的模擬部分。以下修正取代前文只在記憶體驗證保護紀錄的限制。

- **D01**　Mock 開機先要求 OFF。Monitor 從獨立 GuardStore 還原故障鎖、同夜最早截止與關閉狀態、手動 OFF 絕對期限和環境故障狀態。紀錄變更才寫入，成功後才交付決策。寫入失敗強制鎖定。首次可信時間自動讀排程，排程更新不解除保護。手動 ON、舊單調時間、未完成的亮燈要求均不還原。
- **D02**　Mock 的開機 OFF 發生於單調時間 0 的第一次採樣之前。未確認關燈前禁止開燈。新命令仍要求命令後的新鮮樣本。相符回饋的採樣時間可等於確認期限，超過即鎖定。處理較晚時，採樣仍須在期限內且沒有超齡。測試的總呼叫數包含一次開機 OFF。原監控情境逐輪檢查總次數後，再核對運行中的變更次數。
- **D03**　TTL 到期停止輸出可信時間，保留原同步錨點檢查偏差。即使到期當輪或已經失時後才收到大幅跳時，該輪仍回報無效。下一次有效同步後再驗證排程。
- **D04**　原標示 Valid 的有限 ADC 超界先走 Suspect，沿用 suspect_s，未指定時沿用 gap。短暫恢復不產生故障，持續超限才轉故障。已診斷失效仍可直接走 S0，無官方排程時保守關閉。模擬門檻不可套用到實板。

在本機 33e8e15 先加入 14 項測試，未修正核心時含子案例共 18 個斷言失敗。修正後再補儲存失敗及首次採樣逾期等邊界，16 項 P0 測試全數通過。既有 43 項核心測試仍保留。兩種截止政策用不同隔離目錄，避免重用已關閉的同一夜。過期重送案例先在時限內確認亮燈，晚到回饋由 D02 獨立測試。

從根目錄依 README 重編 runner，再執行以下指令。Windows 原生執行時將 GUAVA_WSL 設為 0。

```powershell
$env:PYTHONPATH = "."
$env:GUAVA_WSL = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_p0.py -v
```

MockDisk 以空白隔離目錄代表首次初始化，每個目錄代表一台模擬裝置。guard.bin 與 schedule.bin 分開保存。既有目錄內保護檔缺漏、損毀、裝置不符或殘留寫入暫存檔，一律禁止開燈。此格式只供本機測試，清空整個目錄會被視為新裝置。實板仍須由 D 以受控初始化、場域與裝置識別、NVS 可靠寫入及人工檢修解除流程，實測掉電後不繞過安全鎖。D05～D10 仍待處理。

## 第三階段第一批｜d/core 離線控制

本次範圍為 R3、R4、R6 及 R7 的事件交接。沿用 MQTT v1.1 和 A 的 Mock。每次開機建立一個 Monitor，傳入已驗證的田區與官方夜窗、時間、樣本和命令。每輪僅呼叫一次 Monitor.update，內部使用同一個 step。update 會更新 Input 的光學有效狀態與逾時旗標。呼叫端按回傳目標的變化要求驅動，禁止把驅動受理當成亮燈。

- 低光與高光以不同採樣時間戳的跨度計算。時間過舊、倒序、未來或非有限值不可當作有效量測。可疑時暫時維持輸出，持續超過 suspect_s 轉故障。恢復期間以 RECOVERING 交接，僅容許 S0 正式備援。無官方夜窗時保守關閉。
- 變更燈具命令後，確認必須使用命令後新鮮且健康的燈旁樣本。確認後仍監看持續不符或回饋過期。達逾時鎖住開燈，不能以 S0 重試。feedback_timeout_s 與 feedback_max_age_s 為兩個不同的限制，未核定的正式設定均留空。
- 事件使用裝置、開機 ID 和遞增序號識別。每種類別獨立開案，持續故障不重發，恢復沿用 ID，復發另編。沒有可信時間的故障不補造起訖，保留狀態位元供核對。模擬器僅組裝 AUTO 案例的事件，交由原契約 Receiver 驗證，不實際發布。

在專案根目錄依 README 重新編譯 runner，跑完原基準與 --edges，再用 PowerShell 執行：

```powershell
$env:PYTHONPATH = "."
$env:GUAVA_WSL = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -v
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/contracts -v
```

使用 Windows 原生 runner 時將 GUAVA_WSL 設為 0。tests/core/test_monitor.py 的 5、4、2 秒僅為合成測試的可疑、回饋逾時及回饋時效。T03～05、T08～12、T16、T22、T24 僅驗證模擬分支。TODO D 於實板整合前接入持久化時間及事件、命令 ID、驅動拒絕處理和正式 MQTT 傳輸，需以同一事件核對斷電、重送、ACK 和實際光學結果，硬體核定前保持停用。

## 第三階段第二批｜離線時間與候選比較

沿用上方編譯與測試指令。只跑本批時在 core 的 discover 指令加上 `-p test_planner.py`。輸入來自 v1.1 simulation 範例，Python 先透過 Receiver 驗包，再傳入桌面 runner 的 `--planner` 模式。每組測試使用獨立的 .venv 暫存目錄，只有同組重開程序會共用檔案。涵蓋 T05、T08、T12、T16、T20～23、T27 的模擬控制部分。

1. 每輪用 LocalClock.read 傳入單調秒及本輪可信校時的 UTC 秒。沒有新同步時傳 0，回傳 0 表示失時，傳輸 timestamp 必須為 null。斷網可在 TTL 內續控，期限不含端點。日期超界、倒跳及校時偏差過大當輪關燈，須再次有效同步。模擬用 5 秒跳時容忍度，正式範圍與時限保留 null。
2. 有可信時間後呼叫 Planner.reload。收到新快照時以 install 驗證遞增版本、時序、日期、整對日照和門檻。每輪 select 按臺北日落日配對翌日同源日出。cutoff 是自日落日零點起算的秒數，-1 代表明確只採日出提前量。更新可撤銷來源，當夜門檻和預測凍結至原有效期限，過期缺資料即停止。白天換設定須重新累積低光。
3. 將新鮮原始 ADC 樣本和當輪 Plan 交 runPlan，一輪只執行一次 Monitor。BRIGHTER_LOW 以有效上下限之和減讀值正規化。只有 Decision.on 可交給 Mock。predictedReady 是正常來源的預期時間，不改動 R3。
4. Shadows.evaluate 讀取故障注入旗標、命令變更前的燈態、光學回饋、當夜硬截止及已映射 B 樣本。S1 驗算官方基準，S2 還須連續低光。B 驗證、同步或無污染條件不足時回報 S0，燈態分歧後停用該段 B。注入前已亮不回填開燈時間。候選 at 為首次可決策的實際模擬秒，無時刻時傳 null。候選沒有致動介面。

MockDisk 用暫存檔、校驗碼、重讀比對及檔案替換驗證跨程序還原。二進位格式只限同一編譯版本的隔離模擬，沒有跨平台、抗竄改或實際掉電保證。TODO D 將實際校時事件、已驗證 MQTT 封包及場域識別接到上述介面，使用板端版本化儲存與安全狀態還原。需通過異場域拒收、斷電寫入、漂移與斷網實測再核定參數。B 的校正與映射在本批均使用合成輸入，不代表田間準確度。

## 第三階段第三批｜MQTT v1.1 桌面整合

本批涵蓋 R3、R4、R6、R7 的 T03、T05、T08～13、T16、T22、T24 模擬路徑。依 README 重新編譯 runner，並備妥 Python、Node.js 24 及 .venv/nr 內的 MQTT.js 和 mqtt-packet。這兩個套件在本機由 Node-RED 相依套件提供。只跑本批時可執行下列指令。使用 Windows runner 時將 GUAVA_WSL 設成 0。

```powershell
$env:PYTHONPATH = "."
$env:GUAVA_WSL = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_mqtt.py -v
```

- `src/mqtt/transport.cjs` 使用 MQTT.js 的 MQTT 3.1.1 清潔會話、遺囑、QoS 1 訂閱及發布確認。只允許 guava/sim/ 下的模擬裝置。tests/core/wire.cjs 以記憶體串流模擬 Broker，逐段送入封包，實際編解碼 CONNECT、SUBSCRIBE、PUBLISH、PUBACK，不開網路埠。模擬器與 Python 之間以 Base64 保留原始位元組。
- `src/mqtt/session.py` 的 Session.cycle 先讀取 C++ LocalClock 結果，每輪最多接一包，無包時繼續控制。驗證 topic、容量、QoS、JSON 重複鍵、Schema、場域及 boot。排程透過 snapshot.fields 送 Planner 再驗。桌面轉接限 ADC、整秒命令、int64 排程版本與單精度可精確表示的整數門檻。config_version 的 JSON 編碼限 128 bytes，避免回傳封包超限。這些是本機轉接限制，未修改共用 Schema。
- 命令依 command_id 比對完整內容，相同重回最後 ACK，衝突拒絕。過期、超租期、舊序號、保留命令及失時不執行。錯路由或身分只記錯。C++ step 回報實際受理狀態，拒絕白天 ON、保護鎖及手動 OFF 衝突。無網路不排隊命令。Mock 僅回報受理，因此使用 ACCEPTED／REJECTED，獨立光學確認以同一 event_id 的 CONFIRMED 或 FAILED 交接，失敗也更新命令 ACK。尚無驅動完成訊號，不發 APPLIED。
- ACK 與事件共用 8192 bytes 模擬待送上限，以裝置 seq 對應發布完成回呼。斷線後保留未確認項，重連依原序重發，超限記 OUTBOX_GAP。心跳及遙測只送當下值。無可信起訖的未結案轉入 unresolved，心跳顯示 RECONCILE，禁止偽造恢復時間。未測的感測通道明列 MISSING，候選未注入時為 null。
- 此版 Python 與 Node.js 僅供桌面模擬，命令歷史、未結事件及待送佇列限本次程序。TODO D 於實板整合時以 ESP-MQTT 連接 C 的測試 Broker，實作限量持久化、重連退避、真實開機識別及驅動完成回呼。需驗證 ACL、斷電不重複致動、遺囑、重送與板端記憶體，實機與 LINE 保持停用。

## 第三階段第四批｜LINE 智慧通知模擬

涵蓋 R3、R4、R6、R7 與通知深化的 T03、T05、T08～12、T24、T28 模擬部分。沿用第三批環境及 runner，無須帳號或憑證。下列指令從專案根目錄執行，Windows 原生 runner 將 GUAVA_WSL 改成 0。

```powershell
node node-red/notify/build.cjs
$env:PYTHONPATH = "."
$env:GUAVA_WSL = "1"
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_notify.py -v
```

**交接給 C**　第一行在 .venv 產生 d-notify.json。這份檔案可由 Git 中的 build.cjs 重建。它沿用子流程 a124000000000003 及函式 a124000000000004，與舊版擇一載入。既有 subflow.json 和 C 的 flows.json 仍為前版配對快照。測試在暫存目錄組合新版與 platform.json，不更新正式整合檔。後續由 C 同步兩份快照並保留節點 ID。

- **輸入**　預期 C 已依 MQTT v1.1 驗證及登記事件。測試由第三批 Receiver 驗證，msg.topic 為 guava/sim/esp01/event，msg.payload 是事件物件，可參照 contracts/v1/examples/valid/event.json。僅接受 simulation.json 指定裝置、場域、boot 及 UNSENT。測試不讀取 Token，不建立 HTTP 連線，唯一收件別名為 mock。
- **分級**　REQUESTED 暫存，CONFIRMED 需有相符光學結果才發資訊。主要光照故障與 S0 合併說明，離線及官方資料缺失列為警告。動作逾時、保護鎖、時間或排程失效列為需處理。候選只標示預估，未提供時不推造。相同時刻的燈具動作逾時及保護鎖若原因、命令、回饋一致且序號相鄰，或手動命令間隔一筆 ACK，只發一則警報。
- **去重與恢復**　以裝置、事件 ID、階段和收件別名去重，保留原始事件起點。穩定恢復由 C++ Monitor 判定，通知端核對事件、版本及起訖。恢復包含持續時間、模式變化與其他未結故障。沒有原事件的恢復只留終態待對帳。不同 ID 表示新案。已解除或被取代的舊警告不再排程。
- **輸出**　子流程輸出 msg.payload，status 固定 MOCK_ONLY，包含 event_id、phase、level、retry_key、created、attempts、outcome、text 等。created 與 attempts.at 使用模擬主機的 Unix 毫秒，event_time 來自原始事件。API_ACCEPTED 僅代表假接收器受理，FAILED 與 UNKNOWN 分別代表失敗與結果不明。無推播時不輸出，待送與 SUPERSEDED 可在節點 context 的 ledger 查核。
- **重試**　依 [LINE 推播格式](https://developers.line.biz/en/reference/messaging-api/#send-push-message) 組裝請求並使用 [相同的重試鍵](https://developers.line.biz/en/docs/messaging-api/retrying-api-request/)。送前登記 UUID 與內文，逾時或 5xx 在模擬中等待 1、2 秒，總計最多三次，24 小時後不重試。200 或同鍵已受理的 409 結束，其他 4xx 留查。
- **限制**　Node-RED 預設 context 僅在記憶體，測試可序列化還原狀態，未驗證實際斷電持久化。TODO D 與 C 以通知唯一鍵、已驗證事件和嘗試紀錄接入 SQLite 交易，驗證重啟不重送、落盤失敗不推播。正式 HTTPS、白名單與手機收訊須另經核准，T28 仍需手機證據。

## 第三階段 P1 修正與交接

以 663a014 為基準。342fd1d 先加入 11 項回歸測試，原版出現 10 項斷言失敗及 1 項節點初始化斷言引發的子程序錯誤。後續補測失時停控、傳輸失敗與重連、策略轉停控及心跳亂序。涵蓋 R3～R7 與通知深化，重點為 T03～05、T07～12、T15～16、T22、T24、T28 的模擬部分。

|項目|桌面行為與交接|
|---|---|
|D05|動作確認引用原指令、目標、模式、策略與原因，光學回饋取本輪。遙測維持最新目標。停控時無法合法表達的開燈確認留待對帳。|
|D06|空快取和版本 0 分開，首包 0 可安裝、還原及回報，拒絕同版覆寫。轉接限制仍依第三批說明。|
|D07|正常預測必須匹配 FIELD 或 CWA，NONE 不產生預測。S2 分歧跨時間、日照缺口及改版保留至故障段結束。MQTT 使用核心判定的故障段，B 映射未驗證時顯示不可用原因，只有 S0 能接管備援。|
|D08|以裝置 seq 呼叫 puback 或 publish_failed。失敗、同命令索取及模擬逾時（預設 10 秒）可重交原封包，不延長租期。重連補未結事件，能合法升版時維持原 ID 及起點，原包重送須依事件版本去重。reconnectSimulation 由呼叫端注入新串流與上下線回呼，訂閱成功才上線，失敗以 1～30 秒基準加抖動重試。程序重啟後歷史與 boot 隔離仍待實板驗收。|
|D09|同一環境光告警切換策略時提高 revision，MQTT phase 維持 DEGRADED。僅通知表的 phase 以 DEGRADED@修訂號區分切換，mqtt_phase 保存線上值。C 可沿用 event_id、phase、recipient_alias 唯一鍵。|
|D10|C 應另轉交已驗證、同裝置與同次開機的 guava/sim/esp01/status，保留 msg.retain 布林值。僅明示 false 的較新有效線上心跳可對帳。缺歷史時間另列待對帳，不發假恢復。節點初始化讀取已還原的 ledger，依原到期時間續送 PENDING，保留 UUID、內容與次數。預設記憶體 context 不耐斷電。|

重新編譯 runner 後沿用上方環境變數，執行下列指令。省略 `-p test_p1.py` 可跑所有核心測試。通知端只重建隔離匯出，不覆寫 C 的流程。

```powershell
node node-red/notify/build.cjs
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_p1.py -v
node --test tests/core/line.test.cjs
```

## 第二次審查 V01｜重啟隔離（R7、T13、T16）

以下取代前文桌面模擬使用固定裝置 boot 的說明。v2.1 控制及 MQTT v1.1 欄位不變。

- 每次裝置冷啟動由 Session 產生新的 UUID，套用於遺囑、狀態、事件、遙測與 ACK。斷線重連沿用原 Session、序號與命令紀錄。單調計時、保護鎖、排程快取依原規則處理。
- 模擬主機使用長駐 SimulationHost。僅本機 start_device() 建立新裝置時交接識別，保留歷史事件。禁止由 MQTT 事件、即時心跳、保留心跳或遺囑自行換代。命令只在首次建立時設定 target_boot_id，重送保持原始封包。舊目標只記 boot 錯誤，不受理、不回成功 ACK，也不增加致動次數。
- 測試使用 d.command() 產生當次命令。重現第二次審查的舊案例時，先在重啟前保存 d.command() 回傳值，再重送原包。通知測試使用 notices(d, rows)。模擬主機交付當次識別給 build(responses, deviceBoot)，沿用通知帳本，序號與同輪告警合併按開機區分。無參數 build() 只供靜態範例，設定檔 sim-01 不可當作動態裝置的識別。
- 7cee24f 的三項反例於修正前均失敗。補測舊心跳及斷線重連後，使用上方已編譯的 runner 與相同環境變數，執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_v01.py -v`。
- 此驗收限本機 Mock。實板與平台交接仍需 D、C 確認可信開機來源、舊會話撤銷、主機重啟與通知帳本持久化。UUID 用於識別，不能證明裝置身分。正式驗收須以舊命令跨斷電重投、主機留存歷史及新命令光學確認為證據。

## 第二次審查 V02～V05｜故障、對帳與重送

涵蓋 R5、R6、R7 及 T08、T10～12、T15、T16、T24 的模擬部分。6f3e983 保留六項修正前失敗案例。套用後重新編譯 runner，使用上方相同環境執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_v02_v05.py -v`。

- **V02**　重啟仍有主光故障時，由 Monitor 建立當次開機的觀察事件，原因為 OBSERVED_AFTER_RESTART。舊案留待對帳。config_version 跟隨實際凍結的門檻與預測保存，schedule_version 仍報最新排程。桌面快取的二進位結構已變更，舊版排程快取無法沿用，應提供有效排程重新建立。保護紀錄格式未變，禁止為了換版清除保護鎖。
- **V03**　失時期間已失效的主光在校時後仍失效，另以首次可信觀察時間開案，原因為 OBSERVED_AFTER_SYNC。無可信起點的舊案不補起訖。通知保留初次可疑不發報的規則，已確認故障的策略切換仍須通知。
- **V04**　心跳的 RECONCILE 只表示有歷史缺口。具有可信起點的案件缺席時先標待對帳，允許同事件、同類型、同起點且修訂更高的合法恢復補齊。重複恢復不再發送。
- **V05**　D 模擬主機以 SimulationHost.consume(packet, now) 逐包交接。revision_gaps 記錄事件 ID 與當時缺少的首末修訂，stale_revisions 記錄事件 ID、被隔離版本及已知版本。隔離回傳 None，傳輸仍可確認，應用層略過該包並繼續接收。錯誤開機、起點衝突及同版不同內容仍報錯。共用 Receiver.accept 保持嚴格拒絕舊版。這兩份診斷紀錄只存在主機程序內，尚未接 C 的持久化儲存。

## 第二次審查 V06｜排程時間精度（R3、R4、R6，T03、T05、T08、T22、T27）

MQTT v1.1 仍允許小數秒。D 的桌面核心以整秒決策，排程通過共用驗證後，再檢查三天的田區與官方日出日落、發送、更新、有效期限、凍結及預測時間。全零尾數如 `.000` 可接受。任何非零小數秒（含第七位以後）會拒收整包並在當輪 status.error 回報 `SUBSECOND_UNSUPPORTED`，不截斷、不寫入快取、不占用版本。仍有效的舊排程可續用，無有效排程時停控關燈。修正後可重送相同版本的整秒排程。

本次未改磁碟格式。舊版已截斷的快取無法回推原始精度，升級時若曾使用小數秒來源，應提供經確認的較新整秒排程。測試使用隔離目錄。d8791e8 保存修正前反例，沿用上方 runner 與環境執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_v06.py -v`。

## 第三次審查 G04、G06（R6、R7）

- G04 更新 V05 的交接規則。D 模擬主機先驗證封包，再核對同一事件 ID 的類別、起點與階段。燈具要求可轉確認或失敗，之後結案。故障可由降級轉失敗、同階段重新同步或恢復，失敗不可退回降級，恢復後不可重開。允許首見合法高版快照並保留缺版範圍。
- 對衝突的較高修訂，嚴格入口 `accept` 拋錯，逐包入口 `consume` 回傳 `None`，在記憶體 `event_conflicts` 記錄事件 ID、修訂、原因，不推進版本或通知。真正的同版恢復仍能接收。錯誤開機、同版不同內容及舊版起點衝突仍報錯。這是 D 模擬主機的保護，共用 Receiver 與 C 平台未變。
- G06 命令的 `timestamp`、`expires_at`、`lease_until` 與 V06 排程共用原始字串檢查。任何非零小數秒即回覆 `REJECTED / SUBSECOND_UNSUPPORTED`，不交給控制核心。全零尾數及 AUTO 的空租期仍允許。
- 失敗基準為 `53e90d1`。沿用上方 runner 與環境執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_g04_g06.py -v`。

### G07 手動開燈保護（已核准，R6、R7）

手動 ON 只可覆寫可信光照的明暗門檻。每輪先判定感測健康，再審核命令。只有有效夜間且當輪有效健康狀態為 VALID 時才允許申請或續租，仍須通過既有安全限制。

1. 有效夜間、原燈滅、單次 ADC 為 0 且同輪收到新 ON，若健康判定為 SUSPECT，預期維持 OFF，回覆 `REJECTED / CONTROL_GUARD`。不排隊，不建立或延長租期。相同指令重送沿用拒絕結果，恢復後須用新 ID 重新申請。
2. 初次可疑時已開燈，只維持至原租期（如有）、可疑維持上限、夜窗截止三者最早者。失時、保護鎖及其他安全截止優先。有效 OFF 可立即關閉，AUTO 解除手動後仍受相同安全限制。
3. 確認失效時取消手動 ON，恢復觀察期間繼續拒絕 ON，保留有效手動 OFF。自動控制只容許時間與官方排程有效時按 S0 判斷，否則關閉。S1、S2 不致動。健康恢復後重新判斷雙條件，禁止補執行曾拒絕的命令。

命令結果與燈具目標須分別判讀。若 S0 同輪決定開燈，手動 ON 仍回覆拒絕，開燈事件不綁定被拒命令的 ID。從手動切到 S0 時若目標仍為 ON，不重複切換燈具。

修正前反例保存在 `7543fc6`。沿用上方 runner 與環境執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_g07.py -v`。ADC 為 0 僅是模擬排程的超界樣本，實板診斷由 A 確認。

## 第四次審查 H01、H04、H05（R6、R7，T03、05、09、13、16、22、24）

- H01　D 主機與通知策略均檢查 LAMP_ON／LAMP_OFF 的 REQUESTED 和 CONFIRMED 目標。確認的光學回饋也須與目標一致。已知原命令 ID（含空值）不能在同案換掉。FAILED 可能已切換保護關閉，不能要求它仍保持原目標。衝突包不占修訂，合法同版仍可接收。首見確認要核對目標與回饋，缺少原要求時無法證明原命令關聯。C 平台仍須獨立落實入庫檢查。
- H04　通知以「本事件命令」及「確認時回饋」標示光學確認，其餘階段使用「事件當時光學回饋」。同輪反向時保留原命令、事件時間與回饋。即時狀態另看最新有效遙測。
- H05　時鐘可信、命令合法且僅因所需日照排程缺失而停控時，允許保存 OFF 租期。即使尚無排程可提供亮度門檻，仍可要求關閉。保留模式 MANUAL、策略 BLOCKED、排程無效與燈具目標 OFF。ACCEPTED 僅表示受理，實際燈況看回饋。失時、鎖定、關燈未確認、日期矛盾或保存失敗不得新建租期。重送不延期。排程恢復仍保持 OFF，直到有效 AUTO 或原期限。缺排程時不接受 ON 或 AUTO，租期到期仍停控。

修正前反例保存在 `759380d`。沿用上方 runner 與環境執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_h01_h04_h05.py -v`。通知由 D 的 build.cjs 生成測試副本，C 的最終流程另行整合。

## 第五次審查 J01、J02（R6、R7，T03、05、09～12、15、16、24、28）

### J01 燈旁光學樣本順序

Monitor 在每次開機分別記錄最近通過健康及時間檢查的燈旁採樣毫秒與回饋。沿用 D02 的命令後採樣、最大年齡與確認期限。未來、超齡、命令之前或倒序的樣本不推進記錄。倒序或同毫秒不同回饋視為 UNKNOWN。相同時間與相同回饋的重複輪詢只能在仍新鮮時維持已確認狀態，不得解除後來的不符、確認新命令或重置逾時計時。有效新樣本可在原期限內確認，逾時照常鎖定。重啟後不沿用上一輪開機的採樣時間。

### J02 即時事件交接

MQTT v1.1 的 event 只接受實收旗標為布林 false 的封包。這是傳輸資訊，不在 JSON 新增欄位。D 的 Packet.retain 與 SimulationHost.accept 的 retained 預設為 None。呼叫端應傳入收到的原始旗標，不可將缺值或字串轉成 false。

- 嚴格入口 accept 對保留或不明旗標的事件拋出 ValueError("retained")。逐包入口 consume 回傳 None 並累計 isolated_retained_events，不寫入事件歷史、缺版或重送紀錄。同版即時事件仍可交接。
- D 的新版通知子流程只對 msg.retain 嚴格等於 false 的事件處理通知。保留事件或缺少旗標不建案、不結案、不取消重試。合法保留排程仍可載入，status 仍只用可信即時心跳對帳。
- C 須在入庫前另行隔離保留事件，並將 Broker 實收旗標一路傳到 msg.retain。現有 C 匯出尚未傳遞，直接替換子流程會略過缺旗標的事件。正式聯測前需用保留包、同版即時包、重送及恢復驗證。共用 Receiver、契約及 C 的 flows.json 均未更動。

修正前測試保存在 `28c9f52` 和 `54ad6ba`。沿用上方 runner 及環境執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_j01_j02.py -v` 及 `node --test tests/core/line.test.cjs`。完整 tests/core 另涵蓋嵌入 Node-RED 的通知測試。

## 第六次審查 K01～K03

- K01　ON、OFF、AUTO 只接受實收 retain 為布林 false。true 回 RETAINED，缺值或型別不符回 RETAIN_UNKNOWN。拒絕不占用命令 ID、不推進序號、不取代原 ACK，也不變更租期。排程仍可使用保留快照。
- K02　環境光同毫秒同值可重讀，異值轉 SUSPECT，重讀 VALID 無法清除保護或重設觀察起點。明確故障仍優先。解除初次可疑須較新的有效樣本，確認故障後仍須連續健康樣本。實板由 A 確認時戳解析度。
- K03　傳入 Packet 時須保留實收 QoS 整數，telemetry 用 0，其餘用 1。不可用布林值、浮點數或省略值代替。SimulationHost.consume 先排除保留與不明旗標事件，對通過來源、時間與內容驗證但 QoS 異常的即時事件累加 qos_incident_count，最近 64 筆 (QoS, 事件) 存於 qos_incidents。只在記憶體供診斷，重啟清空，不觸發通知、不占修訂版，同版合法重送可受理。原始 JSON 的 accept 介面不驗證 QoS。聯測時須與 C 核對訂閱 QoS、實收旗標及異常告警處置。

修正前回歸提交為 `055d26f`。依上文重建 runner 後執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_k01_k03.py -v`，共 12 項。原版含子案例共 19 次失敗，修正後全數通過。

## 第七次審查 L01～L03

- **L01（R6、R7，T09、T13）**　同向續租維持可受理。若該輪結束時原動作仍待光學確認，Session 在當次開機內按事件 ID 登記續租 ID。逾時或反向取消時，先交付同輪事件，再將原命令及相關續租的歷史回覆更新為 FAILED，撤下尚待重送的受理 ACK。成功只確認同一個事件，已穩定的續租不新增致動、不虛構 APPLIED。重送只回歷史結果。C 仍須分開呈現受理、動作、租期與最新回饋，防止舊 ACK 覆蓋終態。
- **L02（通知，T10、T16、T28）**　D 生成的模擬通知節點初始化及換代時使用可信 boot。舊開機或無法核對所屬案件的 PENDING 工作在內部帳本轉為 RECONCILE，保留 UUID、內文、嘗試紀錄，等待人工對帳。每次送出前再核對。舊版未寫 boot 的工作可由原案件核對。相同開機仍可重試。這些欄位只用於模擬帳本，不變更 MQTT。整合時由 C 匯入 D 新生成的節點，勿直接套用靜態範例 boot。
- **L03（R6，T20～T23）**　映射 B 同時戳同值不累計，異值中止候選低光段，該時戳重讀仍不可用。若衝突發生於剛達標的採樣，撤回這筆 S2 候選。由較新有效樣本重新累積，S1 及實際致動不受影響，正式備援維持 S0。

修正前提交 `f459ac5`。重建 runner 後依上方環境跑 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_l01_l03.py -v` 及 `node --test tests/core/line.test.cjs`。原版 Python 含子案例 5 次失敗、JS 2 項失敗。完整核心測試會一併呼叫 JS 測試。

## 第八次審查 M01、M02（R6、R7，T09、T10、T12、T13、T15、T24、T28）

- M01　Session 先撤下同輪所有被失敗結果取代的 ACCEPTED，依序排入事件、失敗 ACK。維持 8192 bytes 的待送 JSON 上限。空間不足時，事件可依入列順序撤下必要數量的 ACK 傳輸副本，保留原命令及最新結果供同一開機以原封包重查。遲到的舊 PUBACK 不得刪除新版結果。缺少旗標等拒絕回覆依既有規則不占用命令 ID。若移除 ACK 仍放不下，保留原佇列、記錄缺口。超載撤下或未排入的封包均列入 losses，心跳以 OUTBOX_GAP 提示。無法保證無限斷線的完整性。
- M02　Monitor 同輪先發動作失敗、燈具鎖定，主光獨立開案。通知比對同 boot、有效時間、原因、目標、光學回饋與原始序號，可反序到達。舊序列差 2 需已收到對應主光 DEGRADED 的同輪證據，證據未到不猜測、不壓掉告警。事件仍各自留存。C 需匯入新生成的 D 子流程才能套用。

修正前測試提交 `aadb845`。重建 runner 後執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_m01_m02.py -v` 與 `node --test tests/core/line.test.cjs`。涵蓋 14、17、19 筆及 8192／16384 bytes 對照、遲到確認、無關 ACK、拒絕回覆、重連、逐筆結果重查、自動和手動多重故障、亂序、重送與復發。16384 僅供對照。

## 第九次審查 N01（R6、R7，T09、T12、T24、T28）

當事件已占滿 8192 bytes 待送區，Session 只記下仍在案、尚未排入的 FAILED／DEGRADED 序號。沿用 active 的原快照，標記數受核心在案故障數限制，不另建歷史佇列。下次在線控制輪先核對在案狀態，再依 CRITICAL 優先、同級按原序號補排。沿用原事件 ID、修訂、時間與序號，正常 PUBACK 及逾時重送規則不變。反覆等待同一封包不重複計入 losses。

補排前若已恢復、失時換案或主光策略改變，移除舊標記，依本輪結果發送恢復或新快照。保留 OUTBOX_GAP 提示，已結案且先前遺失的動作紀錄不補造。這是本次開機內的補報，不能替代板端持久化或手機收訊驗證。

修正前回歸提交 `2a5e93b`。沿用上方環境重建 runner，執行 `.\.venv\Scripts\python.exe -B -m unittest discover -s tests/core -p test_n01.py -v`。原版 6 項中含子案例共 4 次失敗，修正後 6/6。驗證 2～5 輪網路切換、正常 PUBACK、部分及完全釋放、遲到確認、逾時重送、解除及切換策略。四輪案例 t=13 保護關閉，釋放空間後 t=14 在原連線收到 LAMP_FAULT 第 1 版，沒有增加致動次數。
