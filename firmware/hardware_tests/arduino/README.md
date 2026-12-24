# A｜Arduino 獨立硬體測試交接（2026-12-20）

此資料夾是 A 依組長要求提供的低壓桌面原型與獨立測試，不是正式主韌體的啟用入口。共同框架基準 8f8225f，A 感測資料模組 559488f，D 比對 e028576。不得取消正式主程式的安全閘、接正式 Broker、接真實燈具或改共同契約。Arduino IDE 一次只開啟一個與資料夾同名的 .ino。

## GPIO（已測原型，非核准量產設定）

| 元件 | GPIO | 限制 |
|---|---|---|
| 環境光敏 AO | 34 | 3.3 V 模組供電；12 位元原始 ADC |
| 燈具光敏 AO | 35 | 3.3 V 模組供電；12 位元原始 ADC。2026-12-23 由 33 改為 35，此前的實測紀錄都是接 33 |
| 電阻式土壤模組 AO | 32 | 原始 ADC，未做百分比校正 |
| DHT11 DATA | 27 | 實物為 DHT11，非 Wokwi DHT22 |
| OLED SDA / SCL | 21 / 22 | 0x3C、0x3D 自動探查，實體位址尚待記錄 |
| RGB 綠色通道 | 18 | 共陽極接 3.3 V、綠色通道串 330 Ω，LOW 亮、HIGH 滅；僅此已測替代接線 |
| 繼電器 IN | 25（預留） | 未接、供電及觸發相容性未確認 |
| WS2812 DI | 18（模擬原型） | 未接實板；與 RGB 替代用 GPIO 互斥 |

模組接線須以已驗證接線為準；改線先斷電。只有 RGB 替代燈具可執行此處兩個輸出測試；不可用於未確認的繼電器、WS2812 或田區燈具。

## 執行方式與結果

Arduino IDE 2.x、ESP32S NodeMCU-32S（板套件及 IDE 精確版本待補），序列監控 115200。已確認函式庫安裝版本：Adafruit GFX Library 2.0.1、Adafruit SSD1306 2.5.18、DHT sensor library 1.4.7、Adafruit Unified Sensor 1.2.0。Wire 隨 ESP32 板套件提供；RGB 與 T4/T5 不需額外 Adafruit 函式庫。

- `A_Sensor_OLED_Test/A_Sensor_OLED_Test.ino`：五路採集與 OLED 顯示。2026-12-20 A 實機複驗，24 筆串列輸出及 OLED 實照已私下提供組長。環境 2878–3142、燈具 2385–2640、土壤均 4095（滿刻度，不能據此校正含水量）；溫度 26.0–26.9 °C、濕度 50–51%。未操作 GPIO18/25。本檔依提供 A 的複驗程式整理，未逐位元組核對其本機燒錄檔。
- `RGB_LED_Blink/RGB_LED_Blink.ino`：已確認替代 RGB LED 可亮滅。每 5 秒交替，程式上電開始切換，僅用於已驗證的低壓替代接線。
- `T4_T5_RGB_Feedback/T4_T5_RGB_Feedback.ino`：串列輸入 4 啟動 T4（初始 OFF，10 秒後 ON），5 啟動 T5（初始 ON，10 秒後 OFF）；40 秒結束並關閉。輸入 0、1 **只標記肉眼觀察滅／亮，不控制燈具**。T4 已取得 40 筆（OFF 2341–2602、ON 2025–2262）。T5 模式尚未驗收；前段原始 observed 不確定不補造；feedback 保持 Unknown，未從 command 推導。ADC 極端暫標 Suspect，不能據此認定拔線。
- 後兩份草稿依先前對話所提供的測試程式恢復，已回報上述實板現象；原始本機 .ino 並未逐位元組核對。這次交接程式未在本離線環境用 Arduino 工具鏈重新編譯。

## 驗收邊界與待辦

這三份 .ino 不構成 hardware.hpp 的 Hardware 實作。正式採集驅動須產生真實時間的 RawSensorFrame 後交 SensorSampler，D 的 SampleFrame／View、requestLamp／tick 仍待整合。R1、R3、R4、R6 對應的共用 T01、08、09、19～21 尚不能由原型宣告通過；補充規格 T1–T7 是不同的一組情境編號。T2、T5、繼電器與 WS2812 相容性、完整輪次待 A 實測。B/D 共同確認 ADC 方向與光學判定門檻，未知維持未知。照片與原始數據保留於私下交接包，未收入 Git。

## 本次變更與回退

僅新增 firmware/hardware_tests/arduino 下四個檔案，不變更正式主韌體或安全閘。用 git apply --check 核對補丁；套用後人工檢查 git diff --cached --stat。若提交後需回退，由 A 在 a/hardware 對本次提交使用 git revert，不重寫其他人歷史。AI 協助整理程式與說明，A 人工核對並複驗。
