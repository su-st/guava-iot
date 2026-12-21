# 第六批｜第二板唯讀站

只在 A＋D 整合版按 README 完成三目標建置，執行 tests/board/check.ps1 及 check_station.ps1。另有 B、C 經核對的隔離副本時，D 以 -Solar、-Platform 測試，並在 check_station.ps1 後執行 python -B tests/board/platform_measured.py <C副本> --locked（使用專案 Python、PYTHONPATH=.）。這是合成資料與臨時庫。

## 本機私有設定

只用全新乾淨 clone。不要傳完整工作目錄、映像、備份、設定、監控紀錄或 .venv。使用當地私有檔案系統，關閉同步，限制讀取權。新建 .venv/readonly 之後將 firmware/board_station/station.example.json 複製為 .venv/readonly/station.local.json。以本機編輯器填入，不能用聊天或命令列傳密碼。缺值要停止。工具只接受 station_read，禁止 RGB、繼電器及 WS2812。

- A 核對板型、GPIO、OLED、電阻式土壤與隔離負載後才確認 isolated。efuse_hex 為 ESP.getEfuseMac() 的低 48 位數值，補滿 12 位十六進位，ESP32 小端記憶體的 MAC 位元組與通常顯示次序不同，雙人核對。身分錯誤會 DEVICE CONFIG BLOCKED。此保護在 Arduino 初始化後，不能預防 SDK 開機時動到 NVS。
- C 提供獨立測試網路的帳號、私人 broker URI（mqtt:// 加數字私網 IPv4 及 1884）、client_id、host_boot。A 管理 ssid、wifi_pass 及可用 ntp。板端啟動產生 deviceBoot。命令不發布，但 command 和 schedule 都要允許 QoS 1 訂閱。approved_config 未核准留空即不接受排程。
- D 核定非零 profile、UTC Unix 秒 earliest/latest（涵蓋整次實驗與建置）、clock_ttl、max_jump、ttl 1–60、lease 1–900，時間皆為秒。adc_ms、dht_ms、adc_age、dht_age 為毫秒，時效大於週期，DHT 至少 2500 ms，gap_s 秒涵蓋 ADC 時效。recovery_samples 至少 2。feedback_timeout、feedback_age 為正秒，無光學致動。防止閾值誤用，唯讀私人版不提供 ON 參數。

在 clone 根目錄使用 PowerShell，逐行成功才繼續。

```powershell
$py = '.\.venv\Scripts\python.exe'
& $py -B tools/station_read.py check
& $py -B tools/station_read.py build
```

私有路徑只建置一次，產生 .venv/readonly/private_station.hpp、build/station_read 與 inventory.json。組態變更後在新副本重建。未產出清單、任一版本不符均不得使用。check 僅驗欄位，不驗密碼可用性、真實板號或授權。一般 station.ini 不啟用私有站台，沒有 localStation 即 NO_STATION。

## 保護及紀錄

唯讀讀取歷史鎖但不回寫 guard。無有效 guard 鎖定控制，保留感測和傳輸。命名空間存在而鍵缺失等同中斷，保全板號、備份、設定與錯誤，禁止刪鍵、重試初始化或換 profile。此規則不保證 Arduino 本身零寫入。首次維護入口仍不開放。RGB 保護維持原樣。

115200 序列中 FIELD 行為獨立採樣，未校時 utc=0，不能計日落。欄位依次為 FIELD,measured,esp01,boot,ms,utc,wifi,mqtt,lock,command,feedback,effective，其後依環境、燈旁、土壤、溫度、濕度各三欄 health,sampled_ms,value。只有原始健康有效才有值。依 boot 與通道 sampled_ms 消除重複取樣，保留原始檔。有效性與光學回饋分開，OFF/UNKNOWN 不等於實際熄燈。序列需要外部監控持續錄檔，UDP 或 MQTT 中斷時不保證回補遙測。

BR-08 保留每包驗證，實測啟動前需完成 C 可信 boot 交接。BR-11a 保留 sim-site 相容值，以站次表另存真實場址代號，嚴查 measured、topic、裝置及 boot。N5-02 的 OUTBOX_GAP／RECONCILE 代表本 boot 曾有缺口，不能推定現在仍離線，也不能以重啟消警。LOCKED 優先，需另外核對原始資料時序。
