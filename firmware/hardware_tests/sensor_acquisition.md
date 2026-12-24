# A｜第二階段：ESP32 感測器採集端

## 責任及交接

基於 A 58c8f54，與 D e028576 的 hardware.hpp 相容；不改契約、核心、MQTT、正式啟動安全閘、board.example.h 或其他組員檔案。本階段不是完整 Hardware 實作，不包含致動、OLED render 或光學判定。只在已核對的低壓桌面原型用獨立 sketch 實測。

- sensor_acquisition.hpp：SensorSource 提供各通道 Sample 與單調時鐘；SensorAcquisition 控制兩組獨立採集排程、保留原始時間並交 SensorSampler。poll(mono_ms) 是唯讀，不會觸發採樣、更新時間或輸出。raw() 為原始快照；健康、方向、時效由 SensorSampler 依注入 profile 處理。
- esp32_sensor_source.hpp：GPIO34/35/32（12 位元 ADC；燈旁原為已測的 33，2026-12-23 改 35，實板待驗）及 GPIO27（DHT11/Adafruit DHT）；明示 begin(true) 才初始化，預設不初始化。未啟用時直接讀取回傳 Missing。該 begin 不是正式安全閘，不應由 production 入口自行放行；本類不讀寫 GPIO18/25。
- 明示配置 AcquisitionTiming，兩組皆預設停用（0）；DHT 正間隔至少 2500 ms（延續已實測程式），非法設定不採集。每批從完成時間計算下一次間隔，不補跑錯過的採樣。沒有人工 delay 等待下一批；實際 DHT 函式庫讀取可能阻塞，D 須測量並與控制迴圈安排合適的執行任務及同步。
- 讀取 ADC 後記下實際完成時間，DHT 溫、濕共用該批次完成時間；讀不到數字的 DHT 通道標 Missing，未新採樣的通道保留時間。單次 ADC 0/4095 由 sampler 標 Suspect，浮接不等於低值；不宣稱自動斷線判定。時鐘回退或負值（refresh 邊界偵測）清除快照並鎖定，重新初始化需由 D 核對開機期。正式單調時鐘要能跨 millis 回繞。
- D 使用同一時基（毫秒）供來源以及 refresh 後的 poll，不能使用 UTC 或另一開機期；現有核心以秒欄位 mono*1000 比較毫秒樣本時間，D 需明確處理同秒截斷造成的未來樣本問題，不把採樣時間篡改成整秒或刷新成查詢時間。
- D 提供正式取樣週期、樣本時效，A/B/D 核定方向與 ADC 參數。示例 profile/週期是測試用；未核准時 env 保持 Suspect，feedback 始終 Unknown，無 GPIO 致動。正式的光學回饋和控制交接留下一階段。
- 此類的 refresh/poll/raw 為單任務使用。跨任務傳完整快照及時間，D 負責同步，不把 raw 參考跨執行緒。未核定的板型、ADC 衰減和斷線診斷方法不作量產承諾。

## Windows 桌面測試

從專案根目錄執行：

```powershell
.\firmware\hardware_tests\build_sampler.cmd
.\firmware\hardware_tests\build_acquisition.cmd
```

預期 30 sensor sampler checks OK、33 sensor acquisition checks OK、17 ESP32 sensor source stub checks OK。後 17 項使用本目錄 arduino_stubs 假函式庫，僅測本 adapter 的呼叫、GPIO 選擇、失敗值、時間與串接；沒有真實 ESP32 SDK、DHT 時序或電氣測量。不可將 stub 加入正式 Arduino 版本的 include path。

## 本次實際桌面驗證

Linux g++ 14.2.0、Python 3.12.16，使用 -std=c++17 -Wall -Wextra -Werror -pedantic。依序套用第一階段、獨立測試程式、第二階段補丁至隔離的共同基準副本：
- 原 sensor_sampler 30 個檢查通過。
- sensor acquisition 33 個檢查、ESP32 source stub 17 個檢查通過；再使用 D e028576 的相同 hardware.hpp 獨立編譯，33 與 17 項同樣通過。
- 既有核心回歸 43 cases / 123 steps，edges 3 cases / 17 steps，契約 8 tests OK。
- Windows/MSVC、真實 Arduino ESP32 工具鏈、獨立實板 sketch 尚無本次執行證據；上列 stub 測試不得視同實板編譯通過。

## 實板獨立複驗（尚待 A 執行）

先保留目前的 A_Sensor_OLED_Test。以確定正常的主板 USB 及現有接線進行；不新增繼電器、WS2812 或真實燈具，不改正式設定。不必重新接 OLED 或燈具；本測試不更新它們。

```powershell
.\firmware\hardware_tests\prepare_acquisition_bench.cmd
```

將本次 Git 追蹤的 .ino、兩個新標頭、第一階段 sampler、原版 hardware.hpp 原樣複製到 .venv/A_Acquisition_Bench（Git 忽略的本機測試副本）。不改共同契約；若副本已存在先改名保留，不覆蓋既有編輯。打開其中 A_Acquisition_Bench.ino，選 NodeMCU-32S 及正確 COM，先驗證編譯後再燒錄；115200 序列監控。安裝版本 Adafruit DHT sensor library 1.4.7、Adafruit Unified Sensor 1.2.0 已由 A 確認；ESP32 及 IDE 版本待記錄。正式 guava_controller.ino 不可燒錄。

預期每秒一筆 mono_ms 以及五路 raw、樣本 ms、health。環境方向未核准，因此 Ambient 原始值即使正常也標 Suspect。DHT 樣本時間在未到下一次採樣時保持相同（約每 2.5 秒更新），而非每次印出重新貼時間。空氣中土壤 4095 標 Suspect，可與先前濕紙巾測試對照；不能宣稱含水量。Feedback=Unknown 不代表燈熄滅。

通過條件：實際編譯與燒錄成功；兩路光敏隨各自遮蔽／恢復改變；DHT 有合理讀值並保留採樣時間；未出現錯誤或輸出控制；保存串列資料及實板版本。實體斷線辨識、繼電器觸發與校准、OLED 正式介面未在本階段驗收。R1 對應共同 T01/08/09 與相關 T19–21，僅支援資料採集部分，不宣告共同測試通過。

## 待辦與回退

A：實板編譯、串列證據與輸入硬體錯誤／復原，逐項核對 RawSensorFrame；D：同時基與取樣時效配置；B/D：亮度方向和校正。通過後再實作 requestLamp、tick、render 與完整 Hardware 外殼。僅新增 A 授權路徑；如需回退，由 A 在自己的分支 git revert 本次提交。勿 merge、rebase 或修改共用程式。AI 生成程式與桌面測試，A 人工執行 Windows 與實板驗證。

## 2026-12-20 本機及實板複驗結果

- Windows MSVC：30、33、17 項檢查全部通過。
- ESP32 實體採集測試：取得 50 筆有效串列紀錄。
- 兩顆光敏電阻皆能獨立反應光線變化。
- ADC 採樣間隔：1000 ms。
- DHT11 採樣間隔：2524 ms。
- 溫度：26.0～26.9 C；濕度：51%。
- 土壤 ADC：4095，標記 Suspect，尚未校正。
- 光學回饋保留 Unknown。
- 繼電器、WS2812 及完整 Hardware 介面仍待驗收。


## 2026-12-20 ADC 設定確認

- 開發板：NodeMCU-32S。
- Arduino ESP32 板套件版本：4.0.0。
- ADC 解析度：程式明確指定 12-bit（0～4095）。
- 核對本機 esp32-hal-adc.c 第 62 行，預設衰減為 ADC_11db。
- 目前驅動未額外修改 ADC 衰減。
- 環境、燈具及土壤分別為 GPIO34、GPIO33、GPIO32。
- HardwareAdapter 保留原始 ADC，由 D 統一處理光照方向。
- 尚未進行獨立電壓校正及外部偏壓電阻測試。

