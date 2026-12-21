
# 中央氣象署日出日沒資料介接

## 資料來源

- 資料集：A-B0062-001
- 官方平台：https://opendata.cwa.gov.tw/
- 開發指南：https://opendata.cwa.gov.tw/devManual/description
- 欄位說明：
  https://opendata.cwa.gov.tw/opendatadoc/Astronomy/B0062-001.pdf

## 模組分工

- cwa_client.py：負責取得官方資料。
- cwa.py：負責解析日出日沒資料。
- compare.py：負責田區與官方時間比對。
- daily.py：負責三日排程與校正整合。

## 使用方式

呼叫 fetch_cwa_payload 時須提供：

- county：縣市名稱
- start_day：起始日期
- end_day：結束日期
- allow_network：是否明確允許網路連線

授權碼由本機環境變數 CWA_API_KEY 取得，
不可寫入程式、公開設定檔或 GitHub。

預設 allow_network=False，不執行網路請求。

取得的資料可交由 parse_cwa_day 解析，
不得將缺失或無效資料視為有效日照資訊。

## 錯誤處理

- 缺少授權碼時拒絕請求。
- 連線及 HTTP 錯誤回報失敗。
- 設定連線逾時及資料容量限制。
- 拒絕轉址及無效 JSON。
- 不在錯誤訊息中輸出授權碼。

## 測試結果

- B 模組測試：66/66 通過。
- MQTT 契約測試：8/8 通過。
- API 測試使用 Mock，未執行真實網路請求。

## 尚待確認

- 由小組確認正式場域及對應縣市。
- 經同意後使用本機授權碼驗證官方 API。
- 確認實際日期查詢與回傳資料完整性。
- 與 C、D 確認正式排程更新及失效處理。

目前已完成資料取得模組及離線測試，
尚未完成正式 API 連線及正式排程驗收。
## 2026-12-21 正式資料取得驗證

屏東縣官方日出日沒資料已成功取得及解析：

| 日期 | 日出 | 日落 |
|---|---|---|
| 2026-12-21 | 06:34 | 17:18 |
| 2026-12-22 | 06:34 | 17:19 |
| 2026-12-23 | 06:35 | 17:19 |

本次確認 timeTo 需指定至所需結束日期的次日。

Python 原生 HTTPS 遇到憑證相容性問題，
改用 Windows PowerShell 保留憑證驗證取得資料，
再由既有 Python 模組解析。

已新增 field_preview.py，供核對實際官方日照
及待確認的田區座標。

預覽 JSON 不直接發布 MQTT 或控制燈具。
實際場域及正式控制設定仍待小組確認。