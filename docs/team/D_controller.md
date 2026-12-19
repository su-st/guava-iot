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
