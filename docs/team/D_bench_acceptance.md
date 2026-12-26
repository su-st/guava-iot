# D、A、C｜12/22 前的實機聯測與停測表

## 先決定今天能做哪一段

- **12/22 老師最低檢核**依本組 v2.0，雛形要讀到感測值並以繼電器控制燈具或負載，另交簡報與海報初稿、共用 Canva 連結，展示 Node-RED 操作及串接畫面。RGB 替代展示要主動說明缺口，不能勾選繼電器完成。先確認 A 可否提供獨立低壓測試與證據。
- **完整專題**須驗收 R1～R8、異常恢復、S0 備援、三個有效日校正、策略比較、通知、歷史及 T01～T28，依 docs/test-plan.md 留證。S1、S2 不致動。
- **溫網室部署**另須場地許可、電源與負載安全、固定與防護、校時、日照與門檻、斷電復原、帳密與 ACL、連續觀測及備份均達到規格第 9.2 節。現階段禁止部署。

A 37089d5 已交付採集、RGB 控制、光學驅動、T5、HardwareAdapter 及 OLED。A 回報獨立上板 36 筆、RGB OFF→ON→OFF 與八行 OLED 正常，FB 仍 Unknown，待遮光復原與繼電器。B cda5b65 尚未同步 R5。C 0e00fd4 原生實測資料庫已通過六類合成訊息，仍須更新測試 boot。D 本版只有採集與低壓 OFF 聯測，兩種 station 都拒絕 ON，無核准設定就不啟動。不得以測試範例填入正式值。

## 一、離線重現與 Claude 驗收

使用獨立工作目錄，git rev-parse HEAD 核對 D 提供的第五批 integration/bench-1221 提交，依 README 完成乾淨建置。下列選用的 B/C 跨組測試另需本機已有對應 Git 物件。僅使用已審查的隔離副本，以下路徑若已存在先核對來源，勿覆寫。依 README 及 tests/board/batch3.md 準備專案 Python、WSL Ubuntu g++、Node.js、PlatformIO。Windows PowerShell 在根目錄執行。

```powershell
# 新工作目錄才需解開副本
New-Item -ItemType Directory .venv/p44 -ErrorAction Stop
git archive -o .venv/p44/b.zip cda5b65
git archive -o .venv/p44/c-new.zip 0e00fd4
foreach ($n in 'b','c-new') {
    .\.venv\Scripts\python.exe -m zipfile -e ".venv/p44/$n.zip" ".venv/p44/$n"
}
$env:PYTHONPATH='.'
.\.venv\Scripts\python.exe -B -m unittest discover -s tests/contracts
& .\tests\board\check.ps1 -Solar .venv/p44/b -Platform .venv/p44/c-new
& .\tests\board\check_station.ps1
.\.venv\Scripts\python.exe -B tests/board/platform_measured.py .venv/p44/c-new
```

最後一項使用 C 原生建庫流程及 D Receiver。舊 3f2fb94 限制模擬來源，0e00fd4 已修正。所有命令只做離線測試或編譯。禁止使用合成 measured JSON 連真實站。不要把測試用 NVS stub 或 Arduino stub 加入實機 include。

## 二、明天依序操作

每步記錄時間、韌體與平台提交、測試者、預期、結果及證據位置。帳密、實測資料庫、原圖、完整 boot、序列與網路設定只存本機私人目錄。異常直接跳到第 15 步。

1. **D＋A 確認板型**。ESP32S NodeMCU-32S 38 pin，PlatformIO nodemcu-32s，Arduino-ESP32 2.0.17、ArduinoJson 7.4.2、DHT 1.4.7、Unified Sensor 1.2.0。OLED 獨立程式使用 GFX 2.0.1、SSD1306 2.5.18。A 實測用 Arduino-ESP32 4.0.0，D 交叉編譯為 2.0.17。兩邊來源碼記錄預設 11 dB，尚未用獨立電壓校正。先核對板標、USB 埠和實際版本，不要直接跨版本燒錄。
2. **A 斷電核線**。環境 34、燈旁 35（2026-12-23 由 33 改）、電阻叉式土壤 32、DHT11 27、OLED 21/22。確認 12 bit、衰減、AO 電壓、地參考、供電能力及感測器型號。GPIO18 共陽 RGB 低亮高滅，不得同接 WS2812。25 僅預留。未確認負載和供電前保持輸出物理隔離。
3. **D 唯讀建置及序列**。只選 station_read。預設缺站台時應印 NO_STATION，不會啟用輸入。獲實板授權後，在 Git 外的私人設定提供 private_station.hpp，定義回傳長生命週期 const Station* 的 localStation()，按 firmware/board_station/station.hpp 填入確認值。私有編譯設定才加 GUAVA_LOCAL_STATION 及私人 include，保持 RGB 關閉。Station 需要輸入核對旗標、實測方向、週期與時效、非零 profile、可信時鐘窗與策略。若未核定則停留離線建置。此次不提供自動上傳目標。另經組長核准後，用已核對的 ESP32 燒錄工具選正確 COM、板型與該次建置清單中的 bootloader、分割表及應用映像和位址，二次核對後寫入，禁止猜位址或清除 NVS。重啟以 115200 監看序列。禁止解除 Mock 上傳閘。
4. **A 核對 ADC**。記錄三路 raw、溫濕度及 ms。單獨遮蔽兩顆光敏，越亮 raw 越低。讀取完成才產生時戳，DHT 兩次採樣至少間隔 2500 ms。對照 A 的獨立程式。未校正土壤只報 raw，飽和不可當乾度。只在核對 3.3V I²C 後設定 oledVerified。A 的 HardwareAdapter.poll 已計算回饋，D 同輪共用，不再重計。核對 OLED CMD 和 FB 分列顯示。
5. **D 看連線與時間**。本機設定輸入私有 Wi-Fi、指定 SNTP 及可信主機 boot。確認 wifi=1 後 utc 從 0 變為合理 Unix 秒，對照臺灣當地時間。時鐘失效、跳時或過期不得開燈。記錄冷啟動、連線、DHT 採集及斷線重送前後的 heap、min、block、stack、cycle。序列為抽樣，另量最壞迴圈、各任務堆疊及長期漂移。
6. **C 啟動私人聯測站**。只准 C 在有權管理的私人網路做 1884，保留 1883。兩端停用匿名、限制來源與每個 topic 權限，測錯密碼及越權必須拒絕。依下方清單修完再接板。D 只用 mqtt://私人IPv4:1884，帳密另傳，不可嵌入 URI。此版無 TLS，只適用核准的隔離網路。序列 boot 帶外交接，兩次 SUBACK 後 mqtt=1。驗證 LWT 離線與重連在線。
7. **C 看 Dashboard**。只用獨立 measured 站，不開模擬裝置。核對 topic、來源、boot、時間、raw 與序列，對照光敏遮擋。保留狀態不能充當新鮮資料。D 通知策略拒絕 measured，不連 LINE。
8. **C 查實測 SQLite**。先通過原版六類入庫測試再接真板。唯讀查詢 `SELECT json_extract(body,'$.data_source'),kind,count(*) FROM messages GROUP BY 1,2`，只可出現 measured。另檢查 rejects、重開資料庫、歷史查詢與重送去重。正式庫不能匯入合成封包。
9. **A 繼電器獨立驗收**。目前阻擋。先交付低壓負載方案、極性、隔離、電源與上電預設 OFF 證據。經核准後由 A 在獨立受控原型上檢查重置不誤動、受控切換及關閉。此版沒有繼電器驅動，不用 GPIO18 代替。
10. **C＋D 命令**。目前以隔離 simulation 站演示 ON、OFF、AUTO。實板期望 ON 被拒絕或安全停控。後續核准版僅有效夜窗測 ON，再 OFF、AUTO、租期到期。重複 ID 不二次致動，過期、錯 boot、未知或保留旗標均拒絕。不要在正式 topic 注入負例。
11. **A＋D 確認光學回饋**。核對 command_id、ACK、目標、動作事件及新採樣時間。APPLIED 只表示目標受理，須另有 tick 的 On/Off 證據。遮擋後未確認則保持 Unknown，逾時鎖定。現階段只驗證 OFF 及模擬流程。
12. **B＋D 異常與 S0**。隔離桌面注入已知故障，正常開燈仍需 R3。環境失效且有有效官方排程才可用 S0，無時間或排程保持 OFF。S1/S2 不致動。未通過下方斷線實驗前，不得把拔線當成 R6 已通過。
13. **C＋D 斷線復原**。先隔離負載，只中斷測試端連線，觀察 LWT、重新訂閱、校時有效期限、可用快取、事件序號與 RECOVERED。核對 OUTBOX_GAP 和 active_event_ids。不得因網路恢復重播舊命令。
14. **D 重啟**。保留現場紀錄，核對 guava-read、guava-rgb 各自命名空間。空白、損毀、profile 不合應鎖定，不能自動清除。已有有效紀錄時確認 OFF 租期、當夜截止及鎖定恢復，ON 不恢復，重發有效排程才能使用。初始安全紀錄尚須另行授權建立，本版不會自動解鎖空板。NVS 模擬寫入不算斷電實測。
15. **停止與復原**。若上電誤亮、發熱、電位異常、重啟、資料串站、匿名可用、錯誤 ACK 或光學不符，立即隔離負載並停測。保存序列與拒收原因，由 A 核線、C 隔離站台、D 核對版本與安全紀錄。回到已驗證的獨立感測展示，不清鎖、不改安全門檻。

## 三、直接交給 C 的修正清單

1. 取得 D 第四批後在隔離副本套用 contracts/v1/validate.py。C 0e00fd4 的 STARTUP.md §6.3 已支援 guava/esp01/，ingest.connect(path, "measured") 已分庫並拒絕來源錯誤的既有庫。保留這些功能。舊版若留下 simulation 約束的實測庫，先封存，再使用新檔名，勿清除舊庫。
2. tests/platform/test_ingest_source.py 的 test_measured_stored_sim_rejected 使用 SIM 的 sim-01、host-1，D 會以 boot_file 拒絕。請改用獨立可信測試 boot，同步改好 telemetry 的 boot_id，保留模擬標記、錯 topic、舊 boot 必須拒絕的反例。舊路由未支援測試依條件跳過屬預期。啟動器也應拒絕預設、空白或相同 boot，避免先宣告就緒再拒收。缺檔時不得沿用舊身分。
3. STARTUP.md §6.2 的雙根 readwrite、匿名回環範例需改為實測專用。裝置只讀 command、schedule，只寫 telemetry、status、event、ack。使用不同平台帳號，只有授權者可發布命令和排程。JOINT_BOARD.md 使用 A 端 1883、VPN 與雙向轉接，與本輪只授權 C 私網 1884 不符。不要照抄或開防火牆。先採板子與 C 同一核准私網，若不在同地，改用離線展示。
4. 保留 --source measured、--clock real、--boot-file、--topic-root guava/esp01/ 及獨立 data/measured/。站名目前沿用 sim-site，待共同確認。C 產生命令期限 30 秒、租期 600 秒須與 D 核准設定一致。D 通知只允許 simulation，正式 LINE 尚未驗收。
5. D 交付 Receiver、範例、板端校驗及聯測腳本。C 回報修正提交、權限核對、測試輸出與去識別畫面。不要傳帳密到 Git。

## 四、交給 A 的外部偏壓診斷實驗

執行 tests/board/adc_diagnostics.py 並傳入本機解壓根目錄。六份 280 筆未校時資料，按檔案及開機分段，前段 86 筆排除。註記僅供事後報告分組。以下是探索性描述，沒有用同一批資料算驗證準確率。

|方法|現象與限制|
|---|---|
|單點 ADC|T6 強光 16～73 落入 T7 環境斷線 0～205 範圍。T3 遮蔽達 4095，極值不能判斷斷線。|
|加持續時間|T6 強光五筆首尾 4 秒、T7 斷線三十筆首尾 29 秒。可減少短暫干擾，但不能排除持續強光。|
|變化及穩定度|T1 環境標準差 21.6、平均相鄰絕對差 8.0。T7 環境斷線為 35.2、8.6。T6 強光為 23.1、41.2。數值受取樣及光源影響，不能直接定門檻。|
|命令與雙路|T4 OFF→ON 燈旁平均降 475.77、環境降 12.37。T6 強光與 T7 環境斷線的環境減燈旁平均都大幅為負。可以提示不一致，不能定位斷線。A 新報告遮光解除後 843～882 超出舊亮燈範圍，不能沿用暫定值。|

請 A 先取得模組正反面、電路圖與元件標記，核對 AO 是分壓、緩衝或其他輸出，確認既有偏壓、供電、輸出阻抗、正常範圍及斷線位置。未完成電氣核對前不接外部偏壓，不預指定電阻或接法。由 A 評估偏壓對正常曲線、ADC 允許範圍及故障可辨性的影響，提出方案再由組長核准。

後續以相同光源及固定距離分組記錄無偏壓基線和核准方案。同次開機涵蓋亮暗、持續強光、單路遮蔽、斷線、復接、RGB 開關，保留雙路 ADC、取樣毫秒、命令、相對位置與獨立真值。按日期與硬體批次分開校正及盲測，報誤報、漏報、復原誤判、偵測延遲及校正偏移。仍重疊就維持可疑／未知，不能宣稱可靠辨識。

## 第五批上板前停止條件

1. 整合目標為 NodeMCU-32S，Arduino-ESP32 2.0.17，DIO 40 MHz，4 MB。這是聯測候選，A 的 Arduino-ESP32 4.0.0 實測證據仍保留。先向 A 取得原 FQBN、編譯日誌、Flash 大小與分割表、原獨立映像和復原方案。D 預設 default.csv 的 NVS 起點 0x9000、長度 0x5000，OTA 資料 0xe000，app0 0x10000、app1 0x150000，各 0x140000。須比對實際板與產出分割表，不能據此猜燒錄位址。
2. 2.0.17 的 cores/esp32/esp32-hal-misc.c 在 setup 前遇到 NO_FREE_PAGES 或 NEW_VERSION_FOUND 會嘗試擦除整個 NVS。命名空間隔離無法防止。原板 NVS 版本、私有備份與復原可行性未核對，或分割不符，都不得啟動降版映像。不可用擦除排錯。
3. A 僅複驗 ADC1 34/35/32（燈旁原為 33）、12 bit 與衰減設定（A 記錄預設 11 dB，確認兩套實際設定及同光源明暗趨勢，保留 raw）、27 DHT11 確認間隔至少 2500 ms 且連續更新、21/22 I²C OLED 初始化與刷新。土壤仍用電阻叉式，未校正不報百分比。唯讀不接輸出，GPIO18 共陽 RGB 與 WS2812 互斥，25 預留。毋須重跑全部光照實驗。
4. 正常韌體不建立空白紀錄。首次維護只允許已確認從未配置的裝置，先隔離電源負載與網路、核對板號與備份、由 D 和 A 複核 profile 與模式、取得獨立授權。離線維護介面 provisionBlank 以板上實讀 eFuse 識別、核准設定與模式對照 FirstUse，只在對應命名空間確定不存在時寫入初始 OFF 並讀回比對。缺失不等於新板，無法證明來源就停。首次程序目前只有介面與 stub 測試，未交付板上維護入口。既有第四批紀錄未綁定板號，不自動遷移或清鎖。任何錯誤、已有紀錄或鎖均停止，保存證據。重新啟動及斷電回讀須另驗。
5. station_read 無 LampDriver.begin，OFF 只表達停控，Unknown 不冒充光學熄滅，無致動也不因逾時新增燈故障。READ_ONLY / NO_ACTUATOR 表示僅採集；GUARD_UNINITIALIZED_OR_INVALID 或 LOCKED 僅允許受限觀察。station_rgb 仍須授權 beginOff，光學未知逾時照常鎖定，ON 一律拒絕。每 boot 最多 48 筆不同命令，滿後新命令觸發 LEDGER_FULL 停控，禁止以重啟規避。停機舊讀值失效。
6. Session 保留八筆一般空間與兩組各七筆的上限，共 22 筆，事件本文每筆至多 4096 B，最壞本文合計 90112 B，另計字串配置、JSON、網路佇列、SDK 與任務堆疊。每輪最多交付三筆，優先 CRITICAL，壅塞高水位先保留已開案的終態。超額未發開案若先恢復就整案捨棄並報 OUTBOX_GAP。失時無可信終態報 RECONCILE，LOCKED 與 OUTBOX_GAP 優先。需現場測 heap、min、block、stack 及長斷線，Session 交付不代表 Broker PUBACK 或平台入庫，重啟不保留 RAM 待送事件。
7. 遠端第一跳為 A 私人 Wi-Fi IPv4 的 1884，A 橋接主動連 C 1884。1883 只供模擬，重播隔離。關閉匿名，最小 ACL，另取兩端管理者授權。C 先改 JOINT_BOARD.md、使用可信且不同的 boot 配對，拒絕 SIM boot。實測 site_id 暫沿用相容識別，不能用它判斷來源。
