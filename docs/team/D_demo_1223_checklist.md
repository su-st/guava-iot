# 12/23 上板操作清單（第二塊板，低壓 LED）

組長：＿＿＿　在場 A：＿＿＿　COM：＿＿＿　**全程有人看管，只接低壓 LED。**

**12/23 晚間更新：燈旁光敏改接 GPIO35（原 GPIO33），環境光敏維持 GPIO34。由組長決定，會告知 A。原因與改版後的測試順序見 `docs/team/D_demo_gpio35.md`。**

**12/24 測試已完成，結果見 [D_demo_1224_results.md](D_demo_1224_results.md)。** 下面保留空白表格，供之後重做時使用。門檻已改成現在用的值。第二版的設定另有四項不同：`phase1_passed=true`、`manual_on=true`、`manual_max_s=300`、`lamp.disconnected_max=21`。

**任何時候看到這些，先拔電再說：** 不該亮卻亮、冒煙、發燙、有焦味、**板子反覆重啟**（`boot=` 一直重複出現）。電壓掉太低時，晶片可能當成正常上電而不鎖定，暗處約 21 秒後會再開燈，所以反覆重啟時不要等。**不要做：** 改數字湊過檢查、用 `erase_flash`、把密碼或備份貼到群組或 AI。

## 0. 中午前先確認（B、C 少一項，晚上燈就不會自動亮）

| ☐ | 誰 | 要有什麼 | 沒有的話 |
|---|---|---|---|
| ☐ | B | 12/23 的**實測**排程檔。12/22 查到 B 的工具只能產生模擬排程 | 最晚等到傍晚。沒有就只測開機與關燈，做到第 7 步 |
| ☐ | C | Broker（1884）能啟動，並多一個**排程發布帳號**（見最下方）。12/22 查到還沒有這個帳號 | 同上 |
| ☐ | C | 筆電與板子連同一個 2.4 GHz 熱點，不用校園 Wi-Fi。記下 C 的 IP：＿＿＿ | IP 會寫進韌體，換了就要重新建置 |
| ☐ | A | **繼電器用獨立 5 V 供電**，GND 與 ESP32 相連。不要從 ESP32 板子取電 | 不接繼電器，只做到第 6 步 |
| ☐ | A | **LED 電源旁有手動開關**，伸手就能關。另帶數位電表 | 不接 LED，只做到第 7 步 A |
| ☐ | A | **第二塊板 GPIO34 與 GND 之間接 10 kΩ 電阻（必須）**。接在板子這一端，拔掉環境光感測器的線時，電阻要還留在板上 | 不建置、不燒錄。環境光門檻是以有這顆電阻為前提 |
| ☑ | A | 新版修改檔已同意並套用（`758f4ba`），不用再套 | |

## 1. 下午：A 量數值，組長填設定（建議 14:00～17:00）

先接成晚上要用的樣子（獨立 5 V、共地、IN 下拉電阻、**GPIO34 對 GND 10 kΩ**），再開始量。用 A 現有的測試程式看原始 ADC 讀值。**每種狀態看 1 分鐘，記最小與最大。** 設定檔 12/22 已建在儲存庫外，已填核定值，其他留空。先私下填 Wi-Fi，再複製到工具讀取的位置，**複製後只改 `.venv\demo` 這一份**：

```powershell
Set-Location C:\guava-iot-demo
New-Item -ItemType Directory .venv\demo
Copy-Item "$HOME\guava-private-1223\demo.local.json" .venv\demo\demo.local.json
notepad .venv\demo\demo.local.json
```

| ☐ | 量什麼 | 記錄 | 填到哪一欄（`demo` 內） |
|---|---|---|---|
| ☐ | 跳帽在 **H**，拍照 | | `relay_active_low` 維持 `false` |
| ☐ | IN 不接 GPIO25，量 IN 對 GND。**用數位電表**，指針電表可能把電壓拉低 | ＿＿ mV | `relay_in_idle_mv`（要在 0～800）。**現在的 0 只是暫填（A 加下拉電阻前量過約 0 V），工具不會擋，今晚接線後要複量，沒複量不可以燒錄** |
| ☐ | IN 對 GND 裝好外部下拉電阻。IN 不接 GPIO25、模組供電時燈是**滅**的 | 滅／亮 | 滅才可填 `external_off_resistor`: `true` |
| ☐ | 裝好電阻、接回 GPIO25，冷上電 10 次＋按 EN 10 次，燈一次都沒閃 | 閃＿＿次 | `boot_trials`: 20、`boot_glitches`: 0 |
| ☐ | 環境光：拔線（10 kΩ 留在板上） | 最大＿＿ | 已填 `disconnected_max`: 0、`valid_min`: 50。讀值要是 **0** |
| ☐ | 環境光：一般室內燈（不要手電筒直照） | 最小＿＿ 最大＿＿ | 已填 `bright_raw`: 1460。最大要**低於 1460**，最小要大於 50 |
| ☐ | 環境光：用手遮暗（不要完全封死） | 最小＿＿ 最大＿＿ | 已填 `dark_raw`: 1672、`valid_max`: 4095。最小要**高於 1672**，最大要小於 4095 |
| ☐ | 燈旁（**GPIO35**，對 GND 接 10 kΩ）：LED 和感測器用不透光套管罩好，拔線 | 最大＿＿ | `lamp.disconnected_max` = 最大；`shielded`: `true` |
| ☐ | 燈旁：燈亮 | 最小＿＿ 最大＿＿ | `lamp.on_min` = 最小－50；`on_max` = 最大＋50 |
| ☐ | 燈旁：燈滅 | 最小＿＿ 最大＿＿ | `lamp.off_min` = 最小－50；`off_max` = 最大＋50（最多 4094） |
| ☐ | 土壤探針型號、有沒有接 OLED | | `soil_probe`: `"resistive_fork"`（叉式）或 `"capacitive_v12"`；`station.oled`: `true`／`false` |

**環境光有一項不符合就停止，不建置、不燒錄。** 先查 10 kΩ 有沒有接對，再重量。仍不符合就重算：`disconnected_max` = 拔線最大、`valid_min` = 拔線最大＋50、`bright_raw` = 室內燈最大＋100、`dark_raw` = 遮暗最小－100。改完由組長重新核定，重跑 `check`，並把新門檻給 B 重做排程。

**讀值要分得開：** 燈亮最小值比拔線最大值高 90 以上，燈滅最小值比燈亮最大值高 200 以上，遮暗最小值比室內燈最大值高 300 以上。分不開就調整套管、感測器位置或分壓電阻後重量，**不要改數字**。

**其他欄位照抄**（D 的建議值，已用離線測試跑過，實板待驗）：

```text
station: isolated=true  profile=1223  ttl=30  lease=600  earliest=1797868800  latest=1798646400
         clock_ttl=14400  max_jump=5  feedback_timeout=5  feedback_age=3
         adc_ms=200  dht_ms=2500  adc_age=1500  dht_age=6000  gap_s=5  recovery_samples=5
         ntp=time.stdtime.gov.tw  client_id=demo-esp01  host_boot=＜C 提供的主機識別＞  approved_config=demo-1223
demo:    supervised=true  low_voltage_led_only=true  max_on_s=600  dark_s=20  bright_s=10  suspect_s=3
         sunrise_margin_s=1800  phase1_passed=false  manual_on=false  manual_max_s=0
lamp:    settle_ms=300  max_gap_ms=1500  samples=3
```

**私下填，不要傳出去：** `ssid`、`wifi_pass`、`user`、`password`（都由 C 私下給）、`broker`（`mqtt://C的IP:1884`）。`efuse_hex` 在第 3 步填，先填 `010203040506` 才能檢查其他欄位。

```powershell
.\.venv\Scripts\python.exe -B tools/demo_station.py check
```

- **通過：** 出現「展示站設定格式通過」。「排程門檻」應是 `valid_min` 50、`on_below` 2473、`off_above` 2685、`valid_max` 4095（12/24 工具輸出；環境光重算過才會不同）。把這四個數字，連同 `demo-1223` 和 C 提供的主機識別給 B 做排程。
- **沒過：** 看「檢查項目」後面的欄位名，回去查那一欄。只寫「停止」通常是 JSON 少了逗號或引號。
- 收到 B 的檔案後核對，要出現「排程通過」。沒過就把檢查項目告訴 B，請 B 重做，不要自己改檔。

```powershell
.\.venv\Scripts\python.exe -B tools/demo_station.py schedule C:\路徑\B的排程.json
```

## 2. 18:30 接線檢查（10 分鐘，**先不要插 USB**）

☐ 跳帽在 H，拍照　☐ 繼電器用獨立 5 V　☐ LED 手動開關在手邊，先關　☐ **LED 先不接到 COM／NO**（留在套管內）　☐ IN 下拉電阻在　☐ **環境光接 GPIO34、燈旁接 GPIO35，兩支腳與 GND 之間各有 10 kΩ**（斷電、拔開感測器後用電表量）　☐ 套管罩好　☐ LED 光照不到環境光感測器　☐ 所有 GND 相連　☐ **GPIO25 到 IN 的線先拔掉**

**沒過：** 對照下午的照片修正，不要先上電試試看。

## 3. 18:40 認板子、備份（10 分鐘）

插 USB。以下全部在**同一個** PowerShell 視窗執行，換視窗就要重貼第一段。`COM5` 改成裝置管理員看到的埠。

```powershell
Set-Location C:\guava-iot-demo
$port = 'COM5'
$et   = '.\.venv\board-tools\Scripts\python.exe'
$esp  = '.\.venv\board-pio\packages\tool-esptoolpy\esptool.py'
$img  = '.\.venv\demo\build\demo_relay'
$app0 = '.\.venv\board-pio\packages\framework-arduinoespressif32\tools\partitions\boot_app0.bin'
$bk   = "$HOME\guava-backup-1223"
New-Item -ItemType Directory $bk
```

```powershell
& $et $esp --chip esp32 --port $port --after no_reset flash_id
```

```powershell
& $et $esp --chip esp32 --port $port --baud 460800 --after no_reset read_flash 0 0x400000 "$bk\a.bin"
```

```powershell
& $et $esp --chip esp32 --port $port --baud 460800 --after no_reset read_flash 0 0x400000 "$bk\b.bin"
```

```powershell
(Get-Item "$bk\a.bin").Length; (Get-FileHash "$bk\a.bin").Hash -eq (Get-FileHash "$bk\b.bin").Hash
```

- **通過：** 第一個指令顯示 `4MB`，最後顯示 `4194304` 和 `True`。
- **連不上：** 卡在 `Connecting...` 就按住板上 BOOT，開始讀再放開。還是不行就換線、換 USB 孔、關掉其他序列視窗。
- **不是 4MB，或兩份不同：** 換線、把 `460800` 改 `115200`，兩份都重讀。**仍不同就停，今晚不燒錄。**

把第一個指令顯示的 `MAC` 換成 `efuse_hex`（位元組順序相反，要用這段轉），填進設定檔：

```powershell
$m = 'aa:bb:cc:dd:ee:ff' -split ':'; [array]::Reverse($m); ($m -join '').ToUpper()
```

## 4. 18:50 建置（約 2 分鐘）

```powershell
.\.venv\Scripts\python.exe -B tools/demo_station.py build
```

- **通過：** 最後一行「僅產生私人映像與 inventory.json」。
- `clean clone`：有專案檔案被改到。執行 `git status`，找 D 處理，不要自己刪。
- `fresh directory` 或停在一半：以前建置過。先把舊的移走，再建置一次（改過設定也要這樣做）：

```powershell
$old = ".venv\demo-old-$(Get-Date -Format HHmmss)"; New-Item -ItemType Directory $old
Move-Item .venv\demo\build,.venv\demo\inventory.json,.venv\demo\private_demo.hpp $old -ErrorAction SilentlyContinue
```

## 5. 18:55 燒錄（**組長核准簽名：＿＿＿**）

核准前確認：☐ 第 1 步每一格都是**實測值**，IN 空接已用數位電表複量　☐ GPIO34、GPIO35 對 GND 各有 10 kΩ，環境光低於 1460／高於 1672 都符合　☐ 誤動作 20 次都是 0　☐ 備份兩份一致　☐ MAC 是這塊板　☐ 第 4 步剛通過　☐ GPIO25 線仍拔掉

先確認映像沒被動過，要出現四個 `True`：

```powershell
(Get-Content .venv\demo\inventory.json -Raw | ConvertFrom-Json).images.PSObject.Properties | ForEach-Object { "$($_.Name) $((Get-FileHash $_.Value[0]).Hash -eq $_.Value[1])" }
```

```powershell
& $et $esp --chip esp32 --port $port --baud 460800 write_flash --flash_mode keep --flash_freq keep --flash_size keep 0x1000 "$img\bootloader.bin" 0x8000 "$img\partitions.bin" 0xe000 $app0 0x10000 "$img\firmware.bin"
```

- **通過：** 出現四次 `Hash of data verified.`。
- **沒過：** 不要拔線，改 `115200` 再執行一次同一個指令。兩次都失敗就還原備份，今晚停止：

```powershell
& $et $esp --chip esp32 --port $port --baud 115200 write_flash --flash_mode keep --flash_freq keep --flash_size keep 0 "$bk\a.bin"
```

## 6. 19:00 開機（GPIO25 線仍拔掉）

另開一個 PowerShell 視窗看訊息，**整晚不要關**（會自動存成 `.log`）。`COM5` 一樣要改：

```powershell
Set-Location C:\guava-iot-demo
.\.venv\board-tools\Scripts\pio.exe device monitor --port COM5 --baud 115200 --dtr 0 --rts 0 -f time -f log2file
```

按一次 EN。每秒有一行 `FIELD`，欄位順序：`FIELD,measured,esp01,boot,毫秒,時間,Wi-Fi,MQTT,鎖定,命令,燈旁,環境光狀態,…`

- **通過：** 出現 `boot=dev-… SUPERVISED_DEMO lock=RAM manual_on=0`。鎖定 `0`、命令 `OFF`、燈旁 `OFF`、環境光 `VALID`。30 秒內 Wi-Fi、MQTT 都是 `1`，時間不是 `0`。
- **接繼電器前，先複測環境光。** 看 `FIELD` 用逗號分開的第 15 個值（第 13 個要是 `VALID`），每種狀態看 1 分鐘：

| ☐ | 狀態 | 通過條件 | 記錄 |
|---|---|---|---|
| ☐ | 開室內燈 | 一直**低於 1460** | 最小＿＿ 最大＿＿ |
| ☐ | 用手遮暗 | 一直**高於 1672** | 最小＿＿ 最大＿＿ |

- **有一項不符合就停止**，不接繼電器、不發布排程。拔電查 GPIO34 的 10 kΩ，仍不符合就回第 1 步重算，B 重做排程，再重新建置與核准燒錄。
- **還沒發布排程前，`strategy=BLOCKED`、`schedule=-1` 和 `SCHEDULE_FAULT` 都是正常的**，這時遮暗或拔線都不會開燈。
- 要重新燒錄時，先在監看視窗按 Ctrl+C，否則 COM 會被占用。

| 看到 | 怎麼辦 |
|---|---|
| `NO_DEMO` | 燒到沒有設定的版本，回第 4 步 |
| `DEVICE CONFIG BLOCKED` | `efuse_hex` 錯，重做第 3 步的換算，再建置、燒錄 |
| `DEMO GATE BLOCKED`、`INPUT CONFIG BLOCKED` | 設定沒填對，回第 1 步 |
| `ABNORMAL RESET / LOCKED` | 不正常重啟（第 7 步 C 故意測的除外）。查 USB 線與供電後重新上電，再出現就停 |
| 燈旁是 `UNKNOWN` | 查燈旁感測器接線與套管，或重量第 1 步的範圍 |
| Wi-Fi 是 `0` | 查熱點是否 2.4 GHz、名稱與密碼 |
| Wi-Fi `1`、MQTT `0` | 查 C 的 Broker 視窗、IP、防火牆、密碼 |
| 時間一直是 `0` | 熱點要能上網，才能校時 |

## 7. 19:10 接上繼電器（依 A → B → C，前一項沒過就不做下一項）

這一步**先不要發布排程**。冷上電是指 USB 和繼電器 5 V 都斷電再接回。

**A. 先不接 LED，用電表量（10 分鐘）**

拔 USB 與繼電器 5 V → 接上 GPIO25 到 IN → 看一眼跳帽在 H → 電表轉到導通檔，接 COM 與 NO → 上電。冷上電 3 次、按 EN 3 次。

- **通過：** COM／NO 從頭到尾**不導通**（電表不叫），鎖定都是 `0`。
- **沒過：** 立即拔電，查跳帽、下拉電阻、接點有沒有接錯。修不好就停，不要接 LED。
- 沒接 LED 時如果開燈，約 5 秒後鎖定是正常的，因為燈旁讀不到亮燈。

**B. 接上 LED 再測（15 分鐘）**

拔電 → 拿開電表 → LED 串 330 Ω 接 COM／NO → 上電 → 打開 LED 手動開關。**冷上電 10 次、按 EN 10 次**，每次看 5 秒。

- **通過：** 20 次燈都沒亮、沒閃，鎖定都是 `0`。閃＿＿次。
- **沒過：** 關 LED 開關並拔電，查跳帽與下拉電阻。**閃一次也算沒過**，修好後 20 次重來。修不好就停。

**C. 故意做一次異常重置（10 分鐘）**

用晶片內建的看門狗讓板子自己重置，不會寫入 Flash。**12/24 實板結果：照下面分三次執行沒有觸發**，因為每個指令都會重新開埠，板子就重開回正常模式。改成用同一次連線寫入這三個暫存器才成功，約 9 秒後重置。以下三行保留作為暫存器與數值的紀錄。原步驟：先在監看視窗按 Ctrl+C，再到第 3 步的視窗逐行執行：

```powershell
& $et $esp --chip esp32 --port $port --no-stub --after no_reset write_mem 0x3FF480A4 0x50D83AA1
```

```powershell
& $et $esp --chip esp32 --port $port --no-stub --before no_reset --after no_reset write_mem 0x3FF48090 0x2DC6C0
```

```powershell
& $et $esp --chip esp32 --port $port --no-stub --before no_reset --after no_reset write_mem 0x3FF4808C 0xC001F800
```

第三行執行後約 20 秒會重置。**馬上**用第 6 步的指令重開監看視窗，然後等，不要按 EN。

- **通過：** 出現 `ABNORMAL RESET / LOCKED`，`reset=` 不是 `1`，鎖定是 `1`，等 60 秒燈都不亮。
- **燈亮了，或 `reset=` 不是 `1` 卻沒有鎖定：** 立即拔電，**今晚停止**，找 D。
- **`reset=1`、沒有出現 `ABNORMAL`：** 是開監看視窗時順便按到 EN，這次不算，重做一次。
- **試兩次都做不出來：** 記「異常重置未驗證」，不要改用短路或降電壓來試。是否繼續第 8 步由組長決定：＿＿＿
- 做完把 USB 和繼電器 5 V 都斷電再接回，鎖定要回到 `0`。

**完成後先不要再重置。**把最後一次 `boot=` 後面的 `dev-…` 給 C 填 `boot.json`。每次重置都會變，變了要重給。

## 8. 19:45 發布排程，測自動開關

環境光感測器先用室內燈照著，由 C 發布：

```powershell
& "C:\Program Files\mosquitto\mosquitto_pub.exe" -h 127.0.0.1 -p 1884 -u 排程帳號 -P 排程帳號密碼 -q 1 -r -t guava/esp01/schedule -f C:\路徑\B的排程.json
```

**通過：** 幾秒內 `DEMO` 那行的 `schedule=` 變成 B 的版本號。沒變：查檔案是否剛通過 `schedule` 核對、有沒有加 `-r`、`host_boot` 是否一致。

| ☐ | 動作 | 通過條件 | 沒過 |
|---|---|---|---|
| ☐ | A. 手遮環境光感測器，不要全黑 | 約 20 秒後燈亮，`EVENT` 有 `DARK_CONFIRMED`，接著燈旁變 `ON` | 讀值是否高過 `dark_raw`。常碰到 4095 就遮鬆一點，太暗反而可能不開燈 |
| ☐ | B. 放開，用室內燈照 | 約 10 秒後燈滅，有 `BRIGHT_CONFIRMED` | 讀值是否低於 `bright_raw`。不要用手電筒，強光會被當成感測器故障，燈反而會亮 |
| ☐ | C. 燈滅時，整條拔掉環境光線 | 約 3 秒後燈亮，有 `CWA_S0` | 接頭是否完全分離，接觸不良可能不會啟動備援 |
| ☐ | D. 接回環境光線，保持室內燈照 | 恢復 `VALID`，約 10 秒後燈滅 | 重插，看讀值是否正常 |
| ☐ | E. 先做 A 讓燈亮，再拔**燈旁**感測器 | 約 5 秒內燈滅，鎖定變 `1`，之後不再亮 | **沒滅就立即拔電，今晚停止** |
| ☐ | F. 接回燈旁線，重新上電，再做一次 A | 鎖定回 `0`，可正常開燈。把新的 `boot` 再給 C 一次 | 回第 6 步 |

- 燈一直反覆開關：LED 的光照到環境光感測器了，拔電後調整位置。
- 燈連續亮滿 10 分鐘會自動鎖定（`MAX_ON_REACHED`），這是保護，重新上電即可。每項測完就讓燈滅。
- 看到 `LIT WHILE LOCKED / GPIO25 RELEASED`：程式已經關不掉燈（跳帽誤插 L 或接點黏住），**馬上關 LED 手動開關並拔電**。
- 今晚已過日落，測不到「日落」這個原因，要改天在日落前遮暗感測器再拍。網頁手動開燈今晚不測。

## 9. 收尾（建議 21:00 前停手）

☐ 關 LED 手動開關　☐ 在監看視窗按 Ctrl+C，保留 `.log`　☐ 拔電　☐ 接線拍照　☐ 記下做到哪一步、哪項沒過　☐ C 關掉 Broker、移除防火牆規則　☐ 備份留在本機，不上傳

---

**給 C：新增排程帳號（下午做，在 C 的專案目錄）。** 重跑 `make_broker.py` 會蓋掉，要再做一次。做完重開 Broker，之後每次重開都要重新發布排程。

```powershell
& "C:\Program Files\mosquitto\mosquitto_passwd.exe" config\mosquitto-measured.passwd 排程帳號
Add-Content -Encoding ascii config\mosquitto-measured.acl "`nuser 排程帳號`ntopic write guava/esp01/schedule"
```
