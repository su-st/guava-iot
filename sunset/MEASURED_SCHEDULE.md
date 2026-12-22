# B｜展示實測排程（CWA）

適用 D 12/22 的低壓展示交接。只產生檔案，不連 Broker、
不燒錄、不控制設備；D 的私人展示版仍須核對後才能使用。
共同 MQTT v1.1 schema、Receiver、控制核心及原模擬入口均未修改。

## 1. 要取得的資料

- 中央氣象署 A-B0062-001 原始 JSON（不要把預覽 JSON、
  模擬 fixture 或合成測試資料當成正式資料）。
- 依實際展示地點確認縣市。場域 ID 必須使用 C/D 約定的路由識別，
  不任意改成地名；device_id 也需與核定設定相符。
- C 提供主機 host boot（不是 ESP32 device boot）。
- D 提供 demo-… 的 config_version 及四個 ADC 門檻：
  on_below、off_above、valid_min、valid_max。
- C/D 確認 seq、schedule_version 發布順序及有效期限。
  兩者應依已發布版本遞增；不可重用舊排程版本。

首次目標日 2026-12-23，需要完整 12/22、12/23、12/24 日出及日落。
若要支援 12/23 至 12/27 每日交付，可先取得 12/22 至 12/28
同一縣市的官方原始資料，每日仍須核對資料及產生當日的新排程。
CWA 授權碼只在本機使用，不寫入檔案、Git 或聊天。
公式與資料來源驗證沿用既有 B 模組；取得方式見 CWA_API.md。

## 2. 本機準備

在 guava-iot 根目錄執行 PowerShell，設定及輸出保存於
Git 工作樹與 OneDrive 之外的私人目錄。

```powershell
$private = Join-Path $HOME "guava-field-private"
New-Item -ItemType Directory -Force -Path "$private\analysis" | Out-Null
Copy-Item .\sunset\examples\measured_config.example.json "$private\measured_config.local.json"
notepad "$private\measured_config.local.json"
```

只填核定的數字和識別，保留欄位名稱。範例的 null 是未核定，
不是可使用的預設值；device_id 的 esp01 也需核對。
門檻照 D 工具印出的原四欄照抄，不做 4095 反轉、百分比換算或 lux 擬合。
必須符合 0 < valid_min <= on_below < off_above <= valid_max <= 4095。
本次展示的方向 BRIGHTER_LOW，單位 ADC。
本機設定不要提交 Git。生成前應確認筆電時間已正確同步。

valid_until 留 null 時，保守地於次日日出失效；
如果 D/C 指定不同的期限，可填具有 +08:00 的整秒 ISO 時間，
須介於次日日出至次日日落。本版不得用同一排程延伸另一個夜晚。
預設期限及所有設定須由 D 驗收；不要自行改值只為通過驗證。

## 3. 當日產生排程

將官方原始 JSON 存在 "$private\raw\cwa_demo.json"。
以下指令要在 12/23 當日（臺灣時間）且取得核定設定之後執行。

```powershell
.\.venv\Scripts\python.exe -m sunset.daily --measured-config "$private\measured_config.local.json" --date 2026-12-23 --cwa-file "$private\raw\cwa_demo.json" --output "$private\analysis\schedule_measured_20261223.json"
```

成功會顯示 Measured schedule JSON OK; pending D validation。
缺少完整三日、識別、核定門檻、日期不符、有效期限錯誤或輸出已
存在，均不會覆蓋原排程。輸出的 timestamp / updated_at 使用
本機當下臺灣時間，向下取整至整秒。禁止把 12/22 的檔案改日期
冒充 12/23 更新；每天依當日和新的版本重產。

排程含 measured、CWA；三日 calc 欄為無效/null，因展示指定
CWA 為來源。田區經緯度及官方與計算差值另外使用 field_preview，
不讓未核定場域資料影響本排程。calibration 暫時 valid=false，
n=0，預測和 S1 為 null，並非 R5 實測已完成。

## 4. 交付前檢核

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/solar -v
.\.venv\Scripts\python.exe -m sunset.integration_demo
```

B 檢查三日完整性、共同 schema、封包容量和 schedule 語意；
不擴充僅接受 simulation/replay 的 Receiver。
D 檢查實測路由、可信 boot、核定參數、版本及實板相容性：

```powershell
.\.venv\Scripts\python.exe -B tools/demo_station.py schedule <B 提供的排程檔>
```

這個工具由 D 在其展示分支執行。B 不執行 D 的建置、燒錄或發布。
只交付核定排程給 D；不得將正式排程、私人設定及實測原始資料提交 Git。
