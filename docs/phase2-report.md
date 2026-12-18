# 第二階段交付報告｜芭樂園智慧綠光驅蛾裝置

**四人可依共同契約獨立開發。** 目前交付可執行的離線框架，未啟用正式致動或通知。起點為規格 v2.0、architecture.md、mqtt-v1.md 三份文件。修改後兩份，其餘清單均新增。規格原件留在本機。

## 1　責任及介面

|人員|已可執行|下一階段責任|
|---|---|---|
|[A](team/A_hardware.md)|SampleFrame、Mock 輸出受理、回饋注入與 View|接真驅動、OLED、電氣及光學診斷|
|[B](team/B_solar.md)|固定 JSON 批次驗證與輸出、日校正及成對照度 CSV 格式|正式田區日照、氣象署、模型、校正與獨立驗證|
|[C](team/C_platform.md)|模擬接收、SQLite 主檔及 CSV、可匯入平台與 Debug|Broker、正式交易、歷史與完整 Dashboard、整合 flows.json|
|[D](team/D_controller.md)|共用契約、step、故障差分、桌面重播入口及獨立 Mock 通知|接入板端時鐘／快取、事件持久化、候選比較、通知與整合|

[啟動指令](../README.md) · [架構](architecture.md) · [封包預算](mqtt-v1.md) · [T01～T28 原驗收矩陣](test-plan.md)

## 2　核准變更

正常來源採確認座標的田區日照，缺失允許有效官方排程搭配健康光感。官方暫缺只要田區與感測有效即可正常，記錄官方缺失。時間失效或主光失效且無官方時保守關閉。S0 僅官方，S1／S2 無致動入口。R5 按官方偏差，正常預測與 S1 各用自己的日落下界。正常重播與韌體預留同一 step，無第二套控制程式。手動 ON 限夜間，命令期限與租期分別檢查。

v1.1 取代未部署草稿，完整 day 與來源、時間／租期雙向條件、事件列舉與修訂、感測／lux 一致性由 Draft 2020-12 驗證。跨日、時效、來源、boot、重送等由 Python 接收端檢核。六種訊息限制詳契約，ESP-MQTT 只列優先試用，未選定實板函式庫。

## 3　實際執行與限制

|檢查|本機結果|
|---|---|
|Python 3.14.4、jsonschema 4.25.1|check_schema、FormatChecker 和 8 個契約測試方法通過。六個正常檔、14 個 Schema 反例及 6 個語義反例符合預期。原四項與外審新增四項均在內。另測逐欄缺失、重複、保留命令、過長租期、復原後再次更新及超限|
|模擬排程|python -m sunset.daily 輸出 JSON，再解析確認為 schedule、SIMULATION、Asia/Taipei。沒有取得即時官方資料|
|C++17|Visual Studio 2026 MSVC x64 編譯完成。原生執行被 Windows 應用程式控制 4551 阻擋，未更改防護。改以現有 Ubuntu g++ 13.3 編譯相同來源，31 組 73 步皆符合預期。測試發現並修復手動到期沿用亮燈，另將日出截止與快取到期分開驗證|
|SQLite／CSV|暫存 DB 重跑兩次均為六筆，關閉重開、查詢、CSV 讀回及每筆契約校驗通過。另已產生 data/simulated/output 下本機範例。未接 Node-RED 正式寫入|
|Node.js 24.15、Node-RED 4.1.20|實際嵌入 runtime 載入 flows.json，無監聽埠。驗證來源合併、Inject、Debug、同事件階段去重、故障與恢復、排除 measured 和 replay。未做瀏覽器人工匯入、Broker 或 LINE 網路測試|
|安全及完整性|測試只包含 Mock，無真實裝置與 HTTP 發送端。正式韌體刻意編譯阻擋。tests/audit.py 使用暫存 Git 目錄檢查 12 個忽略案例、可提交檔案的常見密鑰及信箱模式、T 表編號及規格 SHA-256。此掃描無法保證不存在所有敏感內容。規格雜湊 8AA00E754AAD204E507D412335BEC8AA1D525AB864F53156F84EA1FC0FE0DB29|

### 17 項模擬與正式驗收差距

|編號|合成輸入與預期|範圍|
|---|---|---|
|01～05|白天、白天低光維持關，日落後持續暗開、短強光不關、持續亮關|時間及門檻均為合成設定|
|06～07|主光失效，官方有效走 S0，無官方停控|失效旗標由測試注入，未證明拔線偵測|
|08|命令亮但光學回報滅，保護鎖關閉|回饋到期由測試設定|
|09～10|離線有時間繼續，冷啟無時間停控|未測真網路及 NTP|
|11～12|已判健康解除事件，持續異常不重開，Mock 同階段只收一次|上游連續健康判定與跨重啟去重待接|
|13|租期、AUTO、白天拒絕、超期限制|未接網頁指令|
|14～15|跨午夜、四季代表日、閏日與跨年|僅測已配對的合成夜窗，未測真日照算法或跨年官方取值|
|16～17|到期關閉、同時離線及環境和官方失效分別記錄|未做實機故障注入|

## 4　未執行、風險及組長下一步

1. 實際板型、電源、ADC、亮燈干擾及開路辨識尚無量測，禁止燒錄或採用樣本參數。A 依 T19 先證明低壓安全。D 後續設定故障確認、時效與穩定恢復門檻。
2. B 未有確認座標、可驗證 lux 或三個有效傍晚。保留原始序列並提前安排測點。R5 公式和 S1/S2 是交接規格，正式計算、遮蔽實測資料的重播、策略誤差仍待實作。
3. C 與 D 尚須驗證實板緩衝、JSON 解析峰值、MQTT 重連、ACL、主機連續寫入、ACK 及持久化去重。未提供正式帳號，沒有手機收訊證據。模擬接收器只供離線測試，不能當正式授權層。
4. 可作私有 GitHub 初版候選。根目錄尚未建 Git 歷史，無提交或推送。D 先查 [協作說明](github.md)，核對候選清單、權限及初版標籤，核准後才建立遠端。不要直接整包公開或加入 .venv、原規格、私人原件。組員先各自重跑 README，再按分工開短分支。
5. 下一輪先由 D 鎖定契約及工具版本、C 跑首輪真 MQTT、A 與 D 核對驅動安全、B 確認日期配對。排定 12/20 首次整合與 12/21 部署檢核。正式開發待組長確認。

## 5　最終目錄與文件清單

以下為 Git 忽略規則之外的完整相對路徑，共 79 個檔案，含本報告。另有本機保留的原始 v2.0、.venv 工具與測試輸出、data/simulated/output 的 simulation.sqlite 和 messages.csv，均不交 Git。未實作路徑見架構 §6，不放空白檔。

```text
.gitignore
AGENTS.md
README.md
ai-logs/A/README.md
ai-logs/B/README.md
ai-logs/C/README.md
ai-logs/D/README.md
config/board.example.h
config/platform.env.example
config/policy.example.json
config/secrets.example.h
config/simulation.json
config/site.example.json
contracts/v1/examples/invalid/schema/date.json
contracts/v1/examples/invalid/schema/empty_days.json
contracts/v1/examples/invalid/schema/feedback.json
contracts/v1/examples/invalid/schema/health.json
contracts/v1/examples/invalid/schema/lux.json
contracts/v1/examples/invalid/schema/model.json
contracts/v1/examples/invalid/schema/no_lease.json
contracts/v1/examples/invalid/schema/operation.json
contracts/v1/examples/invalid/schema/phase.json
contracts/v1/examples/invalid/schema/recovery.json
contracts/v1/examples/invalid/schema/revision.json
contracts/v1/examples/invalid/schema/s2.json
contracts/v1/examples/invalid/schema/source.json
contracts/v1/examples/invalid/schema/time_null.json
contracts/v1/examples/invalid/semantic/boot.json
contracts/v1/examples/invalid/semantic/delta.json
contracts/v1/examples/invalid/semantic/expired.json
contracts/v1/examples/invalid/semantic/gap.json
contracts/v1/examples/invalid/semantic/route.json
contracts/v1/examples/invalid/semantic/stale.json
contracts/v1/examples/valid/ack.json
contracts/v1/examples/valid/command.json
contracts/v1/examples/valid/event.json
contracts/v1/examples/valid/schedule.json
contracts/v1/examples/valid/status.json
contracts/v1/examples/valid/telemetry.json
contracts/v1/hardware.hpp
contracts/v1/messages.schema.json
contracts/v1/validate.py
data/README.md
data/simulated/calibration.csv
data/simulated/light.csv
docs/architecture.md
docs/github.md
docs/mqtt-v1.md
docs/phase2-report.md
docs/team/A_hardware.md
docs/team/B_solar.md
docs/team/C_platform.md
docs/team/D_controller.md
docs/test-plan.md
evidence/A/README.md
evidence/B/README.md
evidence/C/README.md
evidence/D/README.md
firmware/guava_controller/guava_controller.ino
firmware/guava_controller/src/core/control.hpp
firmware/guava_controller/src/drivers/mock.hpp
firmware/hardware_tests/README.md
light-calibration/README.md
node-red/README.md
node-red/flows.json
node-red/notify/subflow.json
node-red/platform.json
node-red/storage/demo.py
node-red/storage/schema.sql
requirements.txt
sunset/daily.py
tests/audit.py
tests/contracts/test_boundaries.py
tests/contracts/test_messages.py
tests/core/build.cmd
tests/platform/import.cjs
tests/platform/test_storage.py
tests/replay/runner.cpp
tests/replay/scenarios.py
```
