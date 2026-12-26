# A｜第三階段初版：獨立燈具輸出與光學回饋

基於 a/hardware abf43e3，D e028576，硬體契約 v1.1 不改動。A 僅新增授權範圍；主程式、核心、MQTT、board.example.h 與正式啟用安全閘保留。**只實作已測 3.3 V、共陽極 RGB 綠色腳串 330Ω 的低壓原型 adapter，未驗證繼電器與 WS2812 不操作。** 不接市電或真實田區燈具；斷電後才改線，GPIO18 不可同時接 WS2812。上電至 GPIO 初始化前的硬體安全尚未完整驗證。

## 介面及安全邊界

- lamp_driver.hpp 的 LampDriver 提供與 hardware.hpp 對應的 requestLamp(target_on, action_id)；tick 接同輪 raw 與 checked 樣本，輸出 Feedback。尚未實作整個 Hardware 外殼或 OLED render。D 呼叫順序：明示核准的原型 begin 先要求 OFF；source 初始化；refresh 完成；取同一單調毫秒時鐘；poll 產生 SampleFrame；tick 納入同一份快照；再交 D；命令後需新樣本。D 需處理核心秒欄位與毫秒樣本的比較，不可重標時間。所有操作限單任務或由 D 同步。
- 同 ID 同目標回傳先前受理結果、不再寫 IO；同 ID 異目標或舊 ID 拒絕，ID 0 不受理。新的 OFF 可中止待確認的 ON。新 ID 同目標且輸出指令已知不重寫 IO，但重新起算證據世代。輸出錯誤不假裝成功，失敗 ID 不能隱性重試；以新 ID 請求。時鐘失效鎖定 ON，仍可接受新安全 OFF；ON 寫後時鐘失效會嘗試 OFF。受理或 GPIO 寫入不代表實際亮/滅。
- lamp_optical.hpp 與命令目標無關，要求 B/A/D 核對的、同一固定位置及外光條件下的獨立肉眼亮與滅參考。以原始 ambient ADC 允收區間及互不重疊的 lamp On/Off 參考區間描述一個條件化 profile，輸入有效且在區間才判定；不跨光照情境外推。預設未核定 profile 一律 Unknown，絕不引用 Wokwi 門檻作正式值。
- 只接受健康 Valid、同時基、命令後且穩定期後、新鮮且成對時距合格的樣本。連續至少兩筆不同時間且未超間隔的證據才確認；重複同筆不能累計，過期、飽和、缺值、歧義、外光超出校正條件為 Unknown。命令初期/候選待持續確認為 Pending。D 管理超時及故障生命週期（本模組不改已發事件或自動重試）。光學區間僅支持特定條件下的亮滅證據，近燈端其他光源可能造成混淆；強光、反射、開路和不同位置需補實驗，正式辨識能力未達驗收。
- esp32_rgb_bench_output.hpp 低電位計畫亮、高電位計畫滅，先設定輸出鎖存 OFF 再設輸出；true 只是 GPIO 寫入接口受理，不是光學回饋。GPIO25 完全不操作。未能驗證實際供電、安全復位、WS2812 切換順序，不可宣告正式燈具接入。

## 桌面測試

專案根目錄 PowerShell：
```powershell
.\firmware\hardware_tests\build_lamp.cmd
```
預期 46 lamp driver checks OK、9 RGB bench output stub checks OK。前者涵蓋開機 OFF 但有光、ON 而未亮、OFF 而有光、穩定期、重複採樣、未知/缺失/飽和/外光、過期、同 ID 衝突與新 OFF、時鐘失效；後者驗證純替身 GPIO 呼叫。lamp_stubs 不是真實 Arduino SDK，不得加到實板 include path。

## 本次實際離線驗證

Linux g++ 14.2.0、Python 3.12.16，-std=c++17 -Wall -Wextra -Werror -pedantic。在共同基準隔離副本依序套用 A 第一、二階段及本補丁。
- 30 sampler、33 acquisition、17 ESP32 sensor source stub、46 lamp driver、9 RGB bench output stub 檢查皆通過（共 135）。兩項新測試用 D e028576 的 hardware.hpp 再編譯，46 與 9 項同樣通過。
- 既有 runner 43 cases/123 steps、edges 3 cases/17 steps、契約 8 tests OK。
- 未執行本次 Windows MSVC 或真正 Arduino 工具鏈、GPIO、光學實板驗收。未提交正式 repo 或推送；由 A 在本機確認後提交。

## 首輪實板：收集新參考（尚待執行）

```powershell
.\firmware\hardware_tests\prepare_lamp_bench.cmd
```

從 .venv/A_Lamp_Driver_Bench/A_Lamp_Driver_Bench.ino 開啟 Arduino IDE，選確定正常的 NodeMCU-32S 和正確連接埠，先編譯再燒錄。副本是 repo 的 .ino 與六個 A 標頭及原共同契約，放 Git 忽略目錄，避免在 repo 重複契約或改開機安全閘。保留先前採集測試；只有 GPIO18 已確認原型接線才執行。115200 序列監控。

- 開機要求 OFF，確認 RGB 實際暗才輸入 d，等待 10 秒。
- 輸入 1 下新 ON 命令，實際肉眼亮才輸入 b（若不亮輸入 d，不確定輸入 ?），等待 10 秒。
- 輸入 0 下新 OFF 命令，肉眼暗才輸入 d，等待 10 秒。
- 重複固定位置、光照、距離與方向，至少再做一次。勿同時用手遮蔽光敏或移動燈具；另測外光干擾並清楚標記。
- r 重送同 ID 同目標，預期 accepted=1、不重複 IO；x 同 ID 相反目標，預期 accepted=0、燈不改變。b/d/? 只記肉眼狀態及時間，絕不控制燈或自動設定 Feedback。
- 列印 command/action/accepted、原始雙路 ADC、各自身採樣時間、健康值、光學 Feedback、獨立 observed 與標記時間。這不是既有七情境 CSV 表，保留原始 serial，若需轉 CSV 另按契約核對 source/scenario/boot_id/時間等；不補造。
- 第一輪 profile 預設空，故 Feedback 應始終 Unknown；目的在驗證真實低壓輸出、獨立觀察、時間與新校正資料。桌面測試有 On/Off/Pending，實板工作需再用新參考確認**暫定桌面** profile 後重測正常、未亮、外光干擾、遮蔽與閾值邊界。正式 profile 仍由 A/B/D 核准，正式控制不可啟用。

## 交接與回退

R3/R4/R6，T09/T19–T21 僅部分模組合成測試；未完成共同整合、GPIO 復位安全及實際光學判定。A 收集實板資料、B 分析光學可辨識條件與門檻、D 核准 profile 和 timeout 並整合；光學可靠前保持 Unknown。下一階段 A 實作 OLED render 與完整 Hardware 介面。保留失敗與未驗證項；若需回退只在 a/hardware 執行本次 commit 的 git revert。AI 協助程式與桌面測試，Windows 與實板證據由 A 人工核對。

## 2026-12-20 本機及實板複驗結果

- Windows MSVC：46 項燈具驅動及 9 項 RGB 輸出檢查全部通過。
- RGB LED 替代正式燈具，繼電器及 WS2812 尚未接入。
- 正常亮滅測試共 38 筆，穩定後光學回饋與肉眼觀察一致。
- 燈亮 ADC：549～583；燈滅 ADC：2107～2224。
- 三次命令的回饋確認耗時分別為 3025、2836、2757 ms。
- 遮光干擾測試共 59 筆，ADC 飽和至 4095 時標記 Suspect，回饋 Unknown。
- 後續亮燈 ADC 為 843～882，超出暫時測試範圍，回饋維持 Unknown。
- 遮光解除後的回饋恢復尚未通過驗證。
- T5 已完成 RGB LED 替代燈具熄燈驗證。
- 正式光照校正參數尚未核定，保留原始 ADC。
- 正式硬體安全閘維持停用。

