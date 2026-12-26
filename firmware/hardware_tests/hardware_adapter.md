# A 第四階段｜Hardware 整合與 OLED

## 責任與邊界
- R1、R3、R4、R6；支援 T01 感測、T05 熄燈回饋、T09 回饋及 T19～21 的 A 側資料介面，完整聯測仍由 D 協調。
- 不改 hardware.hpp、主韌體、核心、MQTT 或核准安全閘。
- 依 D 12/20 確認：環境 ADC 方向統一在 D 轉換。整合 adapter 明示 RawForCore，不使用舊的 BrighterLower 反轉。原始快照、有效性與各自採樣時間保留；浮接讀到一般數值並不能證明接線正常。
- 先保留既有 ADC 12-bit 設定；衰減與板端供電待實測核定。未加入斷線分類、校正百分比或現場門檻。
- OLED 顯示 8 行：時間品質、CMD/FB、兩路 ADC、土壤 ADC、溫、濕與 D reason。缺失／可疑／無效／過期／恢復中顯示 -- 與品質，不補零；內建 ASCII 字型，原因截短。
- OLED 初始化失敗不影響控制；不同畫面才傳輸；偵測 I2C 不回應後停止更新，不自動重試。Adafruit display() 無傳輸成功回傳值，ready 不等於面板已呈現，I2C 最壞耗時待實測。呼叫端限制 render 頻率（桌面原型每秒一次）。
- 只使用原有 3.3V 感測及 RGB 替代燈具。繼電器 GPIO25、WS2812、正式場域設定與校正仍停用。

## D 交接界面
單一任務依序執行，下列程式碼只示意組裝，不解除 D 的安全閘。
```cpp
// source：Esp32SensorSource（或替身）；lamp：LampDriver；display：DisplayOutput。
// profile/timing 由 D 注入；HardwareAdapter 交付原始方向 ADC。
// D 在正式入口核准後才可初始化各元件。
guava::HardwareAdapter adapter(source, profile, timing, lamp, display);
guava::Hardware& hw = adapter;
// 每輪：adapter.refresh()，若失敗由 D 保護處理。
// now 必須在 refresh 後讀取，與 source / lamp 同一開機單調時基。
auto frame = hw.poll(now);
// D 核心決策後：hw.requestLamp(target, action_id)；不把受理當光學確認。
// 發命令後重新讀取 now 再呼叫 hw.tick(now)，禁止使用命令前舊時間。
// hw.render(View{frame, clock_valid, target, reason})；使用 D 本輪快照。
```
poll/tick 不新增取樣，同一對樣本不重複計數。adapter 可用 raw() 讀快照。LampDriver 必須另由 D（或隔離 bench）明示初始化；OLED 可不初始化或失效，render 安全返回。D 須先確認 raw 方向轉換僅執行一次。

## 驗證方式
- 桌面：根目錄執行 build_sampler.cmd、build_acquisition.cmd、build_lamp.cmd、build_hardware_adapter.cmd（都在 firmware/hardware_tests）。
- Arduino：執行 prepare_hardware_bench.cmd，開啟 .venv/A_Hardware_Bench/A_Hardware_Bench.ino，選 NodeMCU-32S 與當前 COM，僅使用已驗證的感測器及 RGB 接線。函式庫為 DHT、Adafruit GFX、Adafruit SSD1306 及依賴。不得將 .venv 的本機設定提交。
- 確認 OLED 與串列顯示相符、AMB raw 等於 value，未校時為 INVALID，土壤飽和時 -- SUSPECT。輸入 1/0 輸出亮滅、CMD 改變；光學 profile 空白所以 FB 預期 UNKNOWN，不宣稱確認亮滅。
- OLED 實際版本、板端編譯及顯示、I2C 失效場合與耗時須 A/D 另實測。供電 5V 腳曾量得約 4.4V，3V3 約 3V（指針表），不視為已確認可穩定供應繼電器。
- 回退：D 保持原入口與 Mock；不引用 HardwareAdapter 即可，不改現有獨立 bench，不啟用正式輸出。

## 2026-12-20 開發端驗證
- Linux g++ C++17：Hardware adapter 與畫面格式 46 項、ESP32 OLED 替身 17 項均通過。
- 既有 sampler 30、acquisition 33、ESP32 source 替身 17、lamp 46、RGB 替身 9 項重跑通過。
- 共同框架重播 43 cases / 123 steps、edges 3 cases / 17 steps，契約 8 項通過。
- Arduino 真實板套件、MSVC 本階段測試及實板顯示尚待 A 複驗；替身不等於實機。

## 2026-12-20 Windows 與 ESP32 實板複驗

- Windows MSVC：Hardware 介面與顯示格式 46 項、OLED 替身 17 項全部通過。
- 累計硬體單元檢查 198 項通過。
- ESP32 實板整合取得 36 筆資料，紀錄間隔 1000 ms。
- 環境 ADC raw 與 value 全部相同，未重複反轉。
- 環境 ADC：2512～2594。
- 燈具 ADC：亮燈 1614～1706；熄燈 1726～1825。
- RGB LED 實際完成 OFF、ON、OFF 切換。
- OLED 八行資訊正常顯示，CMD 隨控制命令更新。
- 溫度 25.0～25.9 C；濕度 47～48%。
- 土壤 ADC 4095，正確標記 Suspect。
- 未核定光學參數，FB 維持 Unknown，未由命令推測回饋。
- 繼電器供電相容性、正式光照校正、ADC 衰減及 WS2812 仍待驗證。
- 正式硬體安全閘維持停用。

