# B｜日照與分析

1. **職責**　日照與分析。TODO B 補座標計算、官方解析、校正與比較，交原始檔、模型版本、排除原因、誤差、海報及 Word 格式。
2. **需求**　R1、R2、R5、R6，詳見 [T 表](../test-plan.md)。
3. **可改路徑**　sunset、light-calibration、config/site.example.json、tests/solar，以及自己的 evidence/B、ai-logs/B。
4. **邊界**　不得自行修改 v2.0、其他人目錄或核准設定。共用契約由 D 提版與全組同步，最終 flows.json 僅 C 匯出。
5. **工具**　Python 3.14 與根目錄 requirements.txt。先依 [README](../../README.md) 準備 .venv。
6. **啟動**　根目錄 PowerShell。若用 runner 先依 README 編譯，WSL 版本在 scenarios.py 後加 --wsl。

```powershell
$env:PYTHONPATH = "."
$py = ".\.venv\Scripts\python.exe"
& $py -m sunset.daily
```

7. **模擬**　使用 contracts/v1/examples/valid 和 config/simulation.json，日期固定，不接正式環境。
8. **交接**　輸入 --fixture 排程 JSON，輸出單筆緊湊 JSON 給 C，失敗以非零退出。data/simulated/calibration.csv 是每日輸入，schedule.calibration 是預測輸出。
9. **驗收**　用模擬排程與 light.csv，T06、07、17、18、23、26 檢查有號差、有效日、凍結與驗證集，禁讀未來。
10. **交付**　TODO B 補座標計算、官方解析、校正與比較，交原始檔、模型版本、排除原因、誤差、海報及 Word 格式。 每人另交個人 Word、PPT、AI 使用紀錄與心得，未實測明列。
11. **可交個人 AI 的指令**

> 我是 B，請讀 AGENTS.md、本指南與 v1.1 契約。只改第 3 項授權範圍。僅使用模擬資料測日期與來源缺失，保留官方偏差和正常來源分欄。 先列相依介面，再做單一小改動並執行第 6 項。回報實際結果、差異、限制與待人工驗收。不得推送或使用真實憑證。
