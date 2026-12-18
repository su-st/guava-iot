# C｜平台與資料

1. **職責**　平台與資料。TODO C 完成 Dashboard、Broker、正式儲存及 CSV 匯出，交操作錄影、流程、啟動文件與簡報版型。
2. **需求**　R1、R2、R5、R7、R8，詳見 [T 表](../test-plan.md)。
3. **可改路徑**　node-red/platform.json、node-red/flows.json、node-red/storage、tests/platform、config/platform.env.example，以及自己的 evidence/C、ai-logs/C。
4. **邊界**　不得自行修改 v2.0、其他人目錄或核准設定。共用契約由 D 提版與全組同步，最終 flows.json 僅 C 匯出。
5. **工具**　Node.js 24、Node-RED 4.1.20、Python 3.14 內建 SQLite。後續 Mosquitto 2.x、Dashboard 2.0 待整合。先依 [README](../../README.md) 準備 .venv。
6. **啟動**　根目錄 PowerShell。若用 runner 先依 README 編譯，WSL 版本在 scenarios.py 後加 --wsl。

```powershell
$env:PYTHONPATH = "."
$py = ".\.venv\Scripts\python.exe"
& $py node-red/storage/demo.py
node tests/platform/import.cjs
```

7. **模擬**　使用 contracts/v1/examples/valid 和 config/simulation.json，日期固定，不接正式環境。
8. **交接**　接收六種訊息，向 D 交 event，讀取通知狀態。向 B 提供 messages.csv 和原始 body，排程按原樣傳送。
9. **驗收**　使用 Inject 與 SQLite 模擬主檔，依 T01、13、14、24、25 測重開、去重、命令與未知時段。
10. **交付**　TODO C 完成 Dashboard、Broker、正式儲存及 CSV 匯出，交操作錄影、流程、啟動文件與簡報版型。 每人另交個人 Word、PPT、AI 使用紀錄與心得，未實測明列。
11. **可交個人 AI 的指令**

> 我是 C，請讀 AGENTS.md、本指南與 v1.1 契約。只改第 3 項授權範圍。先測模擬事件到 Debug 和歷史查詢，不改通知規則，不連正式 Broker。 先列相依介面，再做單一小改動並執行第 6 項。回報實際結果、差異、限制與待人工驗收。不得推送或使用真實憑證。
