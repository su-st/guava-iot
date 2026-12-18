# A｜硬體

1. **職責**　硬體。TODO A 實作實機驅動及 OLED，附 GPIO 表、電氣紀錄、原始 ADC、接線照片與 OBS 影片。
2. **需求**　R1、R3、R4、R6，詳見 [T 表](../test-plan.md)。
3. **可改路徑**　firmware/guava_controller/src/drivers、src/display、firmware/hardware_tests、config/board.example.h，以及自己的 evidence/A、ai-logs/A。
4. **邊界**　不得自行修改 v2.0、其他人目錄或核准設定。共用契約由 D 提版與全組同步，最終 flows.json 僅 C 匯出。
5. **工具**　Visual Studio 2026 C++ 桌面工具或 Ubuntu g++ 13。實板後續用 Arduino IDE 2.x，板套件版本待實測。先依 [README](../../README.md) 準備 .venv。
6. **啟動**　根目錄 PowerShell。若用 runner 先依 README 編譯，WSL 版本在 scenarios.py 後加 --wsl。

```powershell
$env:PYTHONPATH = "."
$py = ".\.venv\Scripts\python.exe"
& $py tests/replay/scenarios.py
```

7. **模擬**　使用 contracts/v1/examples/valid 和 config/simulation.json，日期固定，不接正式環境。
8. **交接**　Mock.injected 接 SampleFrame，poll 交給 D，requestLamp 收目標和 action_id，tick 獨立回饋，render 收 View。
9. **驗收**　改合成序列的 feedback，不得從 requested 反推亮燈。T01、09、19～21 核對失敗、亮滅及干擾。
10. **交付**　TODO A 實作實機驅動及 OLED，附 GPIO 表、電氣紀錄、原始 ADC、接線照片與 OBS 影片。 每人另交個人 Word、PPT、AI 使用紀錄與心得，未實測明列。
11. **可交個人 AI 的指令**

> 我是 A，請讀 AGENTS.md、本指南與 v1.1 契約。只改第 3 項授權範圍。在假驅動加入失效讀值案例，保留真實 GPIO 未定及光學回饋獨立。 先列相依介面，再做單一小改動並執行第 6 項。回報實際結果、差異、限制與待人工驗收。不得推送或使用真實憑證。
