# A｜感測資料模組第一階段（桌面合成測試）

## 基準與相依介面

- A 基準：8f8225f；D 比對：e028576。兩個 ZIP 的 Git archive commit 識別已核對，`contracts/v1/hardware.hpp` 逐位元組相同。
- 新增 `SensorSampler`：接收實板採集端未來提供的 `RawSensorFrame`，保留原始值與各通道真實採樣時間，產生共同 `SampleFrame`。
- `SensorProfile` 的 ADC 上限、環境光方向以及 ADC/DHT 時效必須由 A、B、D 核對後提供，預設不把未核定樣本標為 Valid。時效由 D 的 policy 注入，未修改共同設定。
- 舊原型量測顯示越暗 ADC 越大；D 的控制核心使用越大越亮的亮度。只有明示選擇 BrighterLower 時才在輸出副本做 ADC 最大值減原始值；BrighterHigher 原樣輸出。原始資料另保留於 `raw()`，供 A 原始紀錄及後續 D 遙測介面確認。不可在 D 再轉一次。現階段沒有核准正式方向或門檻。
- 只有 Valid 可以使用。單點 ADC 極端作 Suspect，無數據作 Missing（不補零），不可能的值、非有限值或未來時間作 Invalid，超過設定時效作 Stale。若已知斷線但仍讀到 ADC，保留原始值與診斷。未經驗證不能以單一 ADC 宣告已拔線、故障或恢復。更新完整快照時未新採樣的通道應帶原時間；poll 不刷新時間。
- 這是 `Hardware::poll` 的資料處理元件，不是完整 Hardware 實作；尚未連接實際 GPIO、Arduino DHT 驅動、OLED、致動端與光學判定。回饋維持 Unknown；既有 Mock 依注入觀測驗證命令與回饋獨立。

## 測試

從專案根目錄的 PowerShell 執行：

```powershell
.\firmware\hardware_tests\build_sampler.cmd
```

預期 `30 sensor sampler checks OK`。如果編譯失敗不執行舊檔；本次沒有實際執行 Windows/MSVC。

本次在離線 Linux 環境實際執行：

```sh
g++ -std=c++17 -Wall -Wextra -Werror -pedantic -Icontracts/v1 -Ifirmware/guava_controller/src/drivers firmware/hardware_tests/test_sensor_sampler.cpp -o .venv/sensor_sampler
.venv/sensor_sampler
g++ -std=c++17 -Wall -Wextra -Werror -pedantic -Icontracts/v1 -Ifirmware/guava_controller/src/core -Ifirmware/guava_controller/src/drivers tests/replay/runner.cpp -o .venv/runner.exe
PYTHONPATH=. python tests/replay/scenarios.py
PYTHONPATH=. python tests/replay/scenarios.py --edges
PYTHONPATH=. python -m unittest discover -s tests/contracts -v
```

| 項目 | 實際結果 |
|---|---|
| 新資料處理單元測試（合成） | 30 檢查通過 |
| A 基準回歸 | 43 cases / 123 steps；edges 3 cases / 17 steps |
| MQTT 契約回歸 | 8 tests OK |
| D 最新 ZIP 的既有重播（另行編譯） | 43 cases / 123 steps；edges 3 cases / 17 steps |
| 新單元測試使用 D ZIP 中的共同介面重新編譯 | 30 檢查通過 |

工具：ChatGPT（GPT-6.2）；Linux g++ 14.2.0；Python 3.12.16；jsonschema 4.26.0。與共同 README 的 Windows/MSVC、Python 3.14 指定環境不同，待 A 本機複驗。上述均為桌面合成測試，不代表 R1、T01、T08、T09、T19～T21 實機或端到端驗收完成。未修改主韌體的編譯安全閘，未上板、未連線正式 Broker、未提交或推送 GitHub。

## 待辦與交接

- A：以 ESP32 已核對的感測接線與板套件、ADC 設定及 DHT11 實作採集端，輸出帶真實時間的 RawSensorFrame；通過條件是五路正常／缺值／個別故障不互相覆蓋的實測與樣本對照。
- A：實作完整 Hardware 的受理、tick 及 OLED，以已核定參數和光學證據為輸入；通過條件是同 ID 去重、新 OFF 中止待開、開機與關燈仍亮、Pending/Unknown 與獨立回饋、OLED 私有實板照片。正式繼電器及 WS2812 仍停用。
- A/B/D：核對原始 ADC 正/反向、單位、可用範圍及時效；B 校正光學可辨識範圍，D 供應核准 policy 並管理逾時、故障、恢復與控制。
- 原始 CSV、未公開資料、照片及 AI 人工複核原件私存，不隨程式提交。T2、T5、正式負載及補充 Wokwi 情境未全部完成。

回退：本次僅新增本檔、`sensor_sampler.hpp`、`test_sensor_sampler.cpp`、`build_sampler.cmd` 四項，不改既有檔案。尚未提交可移除這四個新增項；提交後以 Git revert 回退 A 的對應提交。
