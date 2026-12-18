# D｜核心與整合

1. **職責**　核心與整合。TODO D 接正式時間、快取、穩定恢復診斷、事件 ID、MQTT、候選重播與 LINE。交版本、控制紀錄、手機截圖和驗收表。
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
10. **交付**　TODO D 接正式時間、快取、穩定恢復診斷、事件 ID、MQTT、候選重播與 LINE。交版本、控制紀錄、手機截圖和驗收表。 每人另交個人 Word、PPT、AI 使用紀錄與心得，未實測明列。
11. **可交個人 AI 的指令**

> 我是 D，請讀 AGENTS.md、本指南與 v1.1 契約。只改第 3 項授權範圍。使用同一 step 擴充回歸案例，禁用真實輸出，避免為重播另寫判斷。 先列相依介面，再做單一小改動並執行第 6 項。回報實際結果、差異、限制與待人工驗收。不得推送或使用真實憑證。

## 控制核心修正版 2.1（專案內部版本，MQTT 維持 v1.1）

- 以臺灣日落日識別同一夜。兩個來源有效時取較早截止，單一來源時用該來源截止。同一晚已記錄的截止不因切換、失效或更新而延後，至下個有效夜晚才解除。一般因光線轉亮而關燈不會鎖整晚。
- 失時、排程中斷等保護狀態取消手動 ON，保留已接受的 OFF。有效 OFF 期間不能直接 ON，先送有效 AUTO 或等到期。恢復後以絕對時間和單調時間較早者為限。
- 初次可疑不開故障。確定失效後，可疑、恢復觀察或再失效均不解除。待連續足量的有效新樣本才發出一次 Ambient 清除訊號。無有效官方排程時維持保守關閉。
- A 須提供與單調時鐘同源的 sampled_ms，僅在診斷通過後回報 Valid。D 從設定載入 Policy.recovery_samples，未設或小於 2 時不自動解除。模擬值 3 僅用於測試。
- D 在板端整合時，須在安全狀態改變時保存 checkpoint，開機先驗證場域、版本及完整性，再以 restore 還原。未能驗證應保持禁止開燈。重啟不得沿用單調時間或手動 ON。此版只驗證記憶體內保存與還原，尚未接 ESP32 非揮發儲存、正式事件 ID、LINE 或實際燈具。
