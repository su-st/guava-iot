# D 第四階段第三批重現方式

在專案根目錄使用 PowerShell、專案 .venv、WSL Ubuntu g++ C++17 及原有 PlatformIO 環境。先跑 `& .\tests\board\check.ps1`，這會產生測試用快照、編譯網路 Mock、檢查禁止上傳、執行 R5 整秒與事件壅塞測試。失敗時保留輸出，勿關閉 assert。

## 選用的跨組測試

先審閱來源，使用 git archive 在 .venv 下解開三個互相隔離的快照。範例使用 a/hardware abf43e3、b/solar cda5b65、c/platform 3f2fb94。路徑須相對於根目錄且以 / 分隔。DHT sensor library 1.4.7、Adafruit Unified Sensor 1.2.0 安裝在專案 PlatformIO 目錄。Broker 參數只供 WSL 測試，需在指定目錄下準備 local/usr/sbin/mosquitto 2.0.18、local/usr/lib/x86_64-linux-gnu 相依庫及 py/paho（paho-mqtt 2.1.0）。沒有本機套件時省略 -Broker，仍可測試離線命令與入庫。

```powershell
$base = '.venv/batch3-abf43e3'
& .\tests\board\check.ps1 -Hardware "$base/a" -Solar "$base/b" -Platform "$base/c3" -Broker "$base/broker"
```

有獲授權的 A 交接資料時，另加 -Measured 指向解壓後含「實測CSV」的根目錄。資料留在 Git 外，重播結果只提供診斷，不發布 MQTT。不同檔案和開機分開，只有開機期毫秒及兩路原始 ADC 進入採樣測試。maxRun 表示基本檢查通過的最長連續筆數，不能證明接線正常或異常解除。

- A 採集建置使用 NodeMCU-32S、12 bit、亮時 ADC 低的原型設定。週期與時效僅供測試。來源不開啟 GPIO，拒絕 ON，回饋 Unknown，不連網。完整 Hardware 仍由 A 交付。
- A 的 poll 可能輸出反向副本。rawFrame 保留健康結果並取回原 ADC，唯一供控制採用的轉向在 runPlan，低亮度用較低的正規化值。原始資料、燈旁光敏及平台均不反轉。實測門檻須由 B/D 核定，禁止套用模擬排程。
- 土壤 SoilProfile 需分開指定裝機與校正型號、乾濕點、方向及 ADC 最大值。目前原型為電阻叉式。預設不載入校正，換電容式 v1.2 不得沿用舊參數。無效、越界或型號不合時百分比為 null。
- Broker 僅使用隨機回環埠、guava/sim/esp01、合成時間及暫存 SQLite。C 的命令函式與入庫模組由測試程式呼叫，Paho 代替兩端網路層。並未啟動 Dashboard、正式通知或實板。重複命令檢查 ACK 及驅動呼叫次數，斷線檢查遺囑與重訂閱。過期命令也佔用序號，後續命令必須使用遞增的新序號。
- 事件一般八格、終態共用額外六格。測試模擬持續官方故障及四次離線復原。無限壅塞、斷電、SDK 已入列後逾時皆不保證送達，需核對 OUTBOX_GAP 與 active_event_ids，勿自動把缺失事件判為已恢復。
