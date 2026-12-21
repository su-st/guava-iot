# FIELD 序列資料轉換為 R5 每日校正紀錄

適用 D 第六批 fd2734c 中 board_station/main.cpp 與 D_read_1222.md 所記載的 27 欄 FIELD 序列格式。此工具只離線分析，不發布 MQTT、不控制設備、不修改共同契約。

## 量測與資料要求

- 保存原始 FIELD 序列檔及離線 records.csv，請勿覆蓋、補值或提交到公開 GitHub。
- 16:00～19:00 建議每 5 秒留一筆資料，一般時段每 20 秒；FIELD 本身每秒輸出一次。兩份紀錄保留原採樣時間，不重新製造樣本或以收到的時間取代原採樣時間。
- R5 只使用環境 LDR A 的有效原始 ADC；BRIGHTER_LOW，原值不反轉。LDR B 保留在原始檔，供光學映射與回饋另行評估。
- 必須在開始、結束時刻之間由現場人員確認沒有人工遮光、手電筒、燈光污染等干擾，以及實際燈具關閉／隔離。唯讀站的 OFF 或 UNKNOWN 並非物理熄燈證明；一旦報告 ON，仍排除。若過程受到人工干擾，另開獨立場次，不能將人工事件視為自然天暗。
- 存下實際 site_id、裝置、boot、韌體版本、設定版本、核准的低光門檻／比較符號／持續時間、ADC 最大時效及最大相鄰取樣間隔。不要使用模擬參數冒充核准設定。校正 session_id 應在同場域與同條件的跨日期紀錄保持一致。
- 使用官方 CWA 日落（本次 2026-12-22 屏東縣 17:19），而不是田區推算日落；之後每日重新核對。田區經緯度及正式日落排程另依核定場址產生。

## 使用方式

1. 由 light-calibration/field_convert.example.json 複製至本機私有工作位置（例如 .venv/field_settings.json）。填妥欄位，不要將實際場域私有設定提交 GitHub。
2. 收集後核對原始資料及人工量測備註。在確實確認整個指定自然光區間無干擾且實際關燈／隔離後，才將 natural_off_verified 改成 true。比較符號 ge 為 >=、gt 為 >，依 D 核定規則填寫。
3. 原始檔使用不帶監控程式自訂前綴、UTF-8 的序列文字，FIELD 開頭必須為 `FIELD,measured,esp01,...`；一般診斷行不用刪除。
4. 於專案根目錄執行（路徑按實際檔名調整）：

```powershell
.\.venv\Scripts\python.exe -m sunset.field_convert --input .venv/field_20261222.log --settings .venv/field_settings.json --output .venv/calibration_20261222.csv
```

產出相同欄位順序的 calibration CSV 單日紀錄及同名 .diagnostics.json。拒絕覆蓋已存在的輸出。若資料未通過，輸出 valid=false 及 exclude_reason，時間與偏差欄保持空白，不能拿去當校正有效日。

校正開始時間取第一次觀察到從較亮轉為低光的有效樣本；低光確認時間取第一個達到核定持續時間的獨立有效樣本。依 boot 與 LDR A sampled_ms 去重，以單調時間計算持續時間，依 UTC 秒及採樣時差建立時間錨點；UTC 為秒級，採樣時間不是精確的次秒物理真值。要求已取得觀察窗最初的有效較亮樣本，並從開始到確認前沒有超齡、無效值、重啟、時鐘異常、相鄰缺口或 ON 回報。採樣間隔及 UTC 解析度限制實際天暗時刻精度。確認後的完整性／回饋／策略比較另行分析。

唯讀站不會製造真實開燈命令、開燈確認或正常策略完成時間，所以 normal_ready、command_at、feedback_at 留空；target_date、cal_version 由後續凍結預測產生。至少三個目標日前的有效日才執行 R5，另保留獨立驗證日期。不能用人工遮光或合成測試補足有效日。

## records.csv

截至 fd2734c，B 尚未取得新版 records.csv 的實際欄位及樣本。待核對後加入獨立解析器，需保留裝置與 boot、採樣時刻（UTC/單調時間）、原始 ADC、健康狀態、光學回饋及資料缺口。不可單純改檔名當成 FIELD 格式。兩份來源如記錄重疊，按 boot+通道 sampled_ms 去重，不當成獨立實測樣本。

## 驗證

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/solar -p test_field_convert.py -v
```

測試全部為合成資料，不代表實際場域、裝置、光照門檻或正式日落排程已驗收。
