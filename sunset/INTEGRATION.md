
# B 日照排程模組串接說明

## 版本資訊

- 共同框架：v2.1
- MQTT 契約：v1.1
- 開發分支：b/solar
- 目前模式：simulation

## 已完成的功能

1. 依日期與經緯度計算日出日落。
2. 氣象署日出日落資料格式解析。
3. 計算田區與官方日照時間差異。
4. 昨日、今日、明日三日排程。
5. R5 三日平均偏差校正。
6. 正常來源及 S1 候選預測時間。
7. MQTT v1.1 排程契約驗證。

## 執行方式

請於專案根目錄執行：

```powershell
.\.venv\Scripts\python.exe -m sunset.integration_demo
```

標準輸出為單筆 UTF-8 JSON。

範例檔案：

sunset/examples/schedule.simulation.json

## C 平台交接

- 輸出可供平台解析 JSON。
- 排程採用 MQTT v1.1 schedule 格式。
- 模擬與正式資料須分開處理。
- 須區分田區計算來源、官方來源及校正結果。
- 模擬路由、發布及接收方式依共同契約與整合安排執行。

## D 控制核心交接

- 提供昨日、今日、明日的日出日落時間。
- 正常來源由 normal_source 表示。
- 校正來源固定為 CWA。
- predicted_ready 為正常來源預測時間。
- s1_ready 為獨立候選預測時間。
- S1 不直接控制燈具，正式備援仍依 S0 規則。
- 範例時間均為整秒。

## 模擬條件

- 固定模擬日期：2026-12-22。
- 校正訓練天數：3 天。
- 合成偏差：-4、-5、-6 分鐘。
- 平均偏差：-5 分鐘。
- predicted_dark：17:17:00。
- predicted_ready：17:19:00。
- s1_ready：17:22:00。

本範例使用合成場域、氣象署格式資料及觀測紀錄，
不代表正式田區量測。

範例包含固定的時間、來源、場域及排程版本，
應使用共同模擬環境測試，不可視為即時排程。

## 測試方式

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/solar -v
.\.venv\Scripts\python.exe -m unittest discover -s tests/contracts -v
```

測試結果：

- 個人測試：56/56 通過。
- 共同契約測試：8/8 通過。

## 尚待確認

- 真實場域資料及正式氣象署資料取得。
- R5 非整數秒偏差與 D 新核心的相容性。
- 實際控制參數。
- 光敏電阻校正及獨立驗證。
- S0、S1、S2 正式實驗比較。
- 與 C、D 進行整合測試。

本模組尚未接入正式 MQTT Broker，
不控制實際硬體，也不包含私人憑證。
