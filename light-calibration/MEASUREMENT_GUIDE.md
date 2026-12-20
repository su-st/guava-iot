
# B 實測資料蒐集與分析規格

適用版本：共同框架 v2.1、MQTT v1.1

本文件為資料分析與驗收說明，不修改共同契約、
硬體驅動及控制邏輯。

## 1. 原始遙測資料

沿用 MQTT v1.1 telemetry 欄位：

| 欄位 | 分析用途 |
|---|---|
| device_id、site_id | 裝置及場域識別 |
| boot_id、seq | 開機及資料序號識別 |
| timestamp、time_valid | 採樣時間與時間有效性 |
| uptime_ms | 單調時間輔助檢查 |
| ambient_raw | LDR A 原始 ADC |
| lamp_sensor_raw | LDR B 原始 ADC |
| ambient_health、channel_health | 感測器健康狀態 |
| channel_age_ms | 資料時效及同步檢查 |
| lamp_command | 燈具控制命令 |
| lamp_feedback | 實際燈具回饋 |
| config_version | 設定版本 |
| schedule_version | 日照排程版本 |
| firmware_version | 韌體版本 |
| control_strategy | 實際控制策略 |
| decision_reason | 控制判斷原因 |
| data_source | 區分模擬、重播及實測 |

量測場次、測試情境及參考設備資訊另行記錄，
不新增 MQTT 欄位。

## 2. 光照量測資料

沿用 data/simulated/light.csv 的欄位：

- data_source
- timestamp
- sensor_id
- ambient_raw
- reference_lux
- reference_type
- reference_device
- condition_id
- session_id
- supply_voltage
- location
- notes

雙 LDR 分別保留原始讀值，並與同時段的
燈具回饋、健康狀態及採樣時間核對。

測試情境依小組硬體測試安排執行。

有可信參考設備時，以 8 至 12 種亮度、
每種至少 5 筆為目標。

無可信照度參考時，reference_lux 留空，
不得補零或輸出未驗證的照度估值。

訓練與驗證資料依場次或條件整組切分，
避免相同量測序列同時用於訓練及驗證。

## 3. R5 每日自我校正紀錄

沿用 data/simulated/calibration.csv 的欄位：

- data_source、site_id、date、session_id
- config_version、normal_source、calibration_source
- sunset_ref
- dark_start
- dark_confirmed
- normal_ready
- command_at
- feedback_at
- offset_min
- valid、exclude_reason
- target_date、cal_version

校正基準固定使用官方日落時間：

offset_min = (dark_start - sunset_ref) / 60 秒

須保留至少三個真實有效校正日，
並使用後續獨立日期進行誤差驗證。

目標日期及未來資料不得參與訓練。

## 4. 分析及驗收

### T17 照度估算

- 比較線性與非線性模型。
- 記錄模型版本、係數及有效範圍。
- 使用獨立驗證集計算 MAE、RMSE。
- 無可信參考時僅呈現 ADC。

### T18 門檻判斷比較

- 比較同一場景下 ADC 與估算 lux 的判斷一致率。
- 不預設 lux 模型一定較準確。
- 門檻須依核定設定及有效參考條件使用。

### T20、T21 雙 LDR 輔助條件

- 使用實際確認關燈且無光照干擾的同步樣本。
- B 感測器映射須經獨立驗證。
- 不使用亮燈污染資料補造環境光資訊。

### T23 策略比較

- S0、S1、S2 使用相同有效原始資料重播。
- 保留策略時間、誤差、可用性及退回原因。
- S1、S2 只供候選分析，不直接控制燈具。
- 正式備援維持 S0。

### T25 資料完整性

- 保留校正日期、驗證日期及資料來源。
- 缺值、故障及時間無效須保留原因。
- 不以合成資料取代真實量測結果。

## 5. 資料管理

- 模擬、重播及實測資料分開。
- 保存原始紀錄，不覆蓋或補造缺值。
- 正式實測原始檔及私人場域資料不推送至公開 GitHub。
- 未完成量測或驗證的項目明確標示尚未驗證。

目前狀態：資料欄位及分析方式已整理，
正式校正、模型及策略比較等待實測資料。
