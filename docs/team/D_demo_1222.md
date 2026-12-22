# 低壓繼電器展示版（第二塊板）

分支 `d/demo-relay`，自 `27a11e2` 開出，只在本機。**僅限有人看管、只接低壓 LED 的展示**，不是正式韌體，也不能裝到田區。尚未燒錄，下列行為都只有離線測試證據。

## 行為

| 情境 | 結果 | 事件原因（MQTT `decision_reason`） | 通知顯示 |
|---|---|---|---|
| 日落前已經夠暗，到達日落 | 自動開燈 | `SUNSET_REACHED` | 日落 |
| 日落後低光持續 `dark_s` 秒 | 自動開燈 | `DARK_CONFIRMED` | 光照 |
| 光照恢復持續 `bright_s` 秒 | 自動關燈 | `BRIGHT_CONFIRMED` | 光照 |
| 拔除環境光感測器，夜間 | 約 3 秒後改 S0 並開燈 | `CWA_S0`，另有 `AMBIENT_FAULT` | 備援 |
| 拔除環境光感測器，白天 | 只通報，不開燈 | `AMBIENT_FAULT` | 備援 |
| 接回感測器 | 恢復正常並依光照關燈 | `AMBIENT_FAULT`／`RECOVERED` | 備援 |
| 接近隔日日出 | 關燈 | `CUTOFF_REACHED` | 日落（夜間時段結束） |
| 網頁 OFF | 關燈 | `MANUAL` | 手動 |
| 手動結束或租期到期 | 回到自動 | `MANUAL_ENDED` | 手動（返回自動） |
| 燈沒亮、燈旁感測器拔除、暗值飽和 | 關燈並鎖定，重新上電才解除 | `FEEDBACK_MISMATCH`／`FEEDBACK_UNCONFIRMED` | 燈具故障通知，不另列觸發 |
| 超過單次亮燈上限 `max_on_s` | 關燈並鎖定，重新上電才解除 | 無獨立事件，看狀態 `BLOCKED` 與序列 `MAX_ON_REACHED` | 無 |

- MQTT 契約欄位未改，仍為 v1.1，只新增 `decision_reason` 的字串值。
- 遙測保留土壤原始 ADC、DHT11 溫度與濕度。土壤未校正，不給百分比。
- R7：預設 `manual_on=false`，網頁 ON 回 `REJECTED/MANUAL_DISABLED`，OFF 與 AUTO 可用。
- 第二階段：設定 `phase1_passed=true`、`manual_on=true` 及 `manual_max_s`（30 秒以上，至少比 `max_on_s` 少 10 秒）後重新建置，並另行核准燒錄。`phase1_passed` 由 D 確認實拍通過後填寫。
- 手動 ON 只限夜間，到期自動回 AUTO。先前已連續亮燈的時間會從額度扣除，不足就拒絕，避免碰到單次上限而鎖定。
- 安全鎖定、時間無效、感測故障、無有效排程、手動 OFF 期間都拒絕手動 ON，並在 ACK 寫明原因。停機鎖定時也會回 `SAFETY_LOCK`。
- 手動中拔除環境光感測器，會在確認故障後（約 `suspect_s` 秒）結束手動並改由 S0 控制。
- 限制：遮光到讀值飽和（4095）會被視為感測故障，走 S0 而不是正常開燈。拍攝正常開燈時不要完全封死感測器。

## 安全界線

- 開機第一個動作就是把 GPIO25 設為不動作。重置期間腳位是高阻，仍要靠外部電阻。
- 沒有私人設定的公開建置完全不碰 GPIO25。
- 開燈需同時符合：板號相符、有人看管、低壓 LED、冷上電測試通過、當輪光學回饋已確認 OFF。
- 安全鎖只存記憶體，斷電就解除。這是此展示版獨有的放寬。唯讀站與正式站的禁止開燈保護未改。
- 主迴圈停住超過 5 秒由看門狗重置（實板待驗）。
- 只有正常上電或按 EN 才從未鎖定開始。看門狗、當機、欠壓、軟體重啟或不明原因重置後，維持關燈鎖定並通報燈具異常，序列印 `ABNORMAL RESET / LOCKED`。排除原因後重新上電才解除。
- 鎖定並命令關燈 1 秒後，若燈旁仍判定亮，GPIO25 改為高阻，交由外部電阻關燈，序列印 `LIT WHILE LOCKED / GPIO25 RELEASED`。**這無法處理接點黏住，也救不了跳帽誤插 L**（IN 有下拉電阻，高阻時仍是低電位），這兩種情況請直接斷電。
- 校時小幅倒退（在 `max_jump` 內，可設 2～10 秒）時，時間停住不倒退，不會熄燈。超出範圍才判失效，並立即重新校時（連續被拒時至少間隔 15 秒）。
- 燈旁回饋時限 `feedback_timeout` 預設 5 秒，上限 10 秒。

## A 要交

第二塊板 A 回報測試正常，展示以此板為目標（A 回報，D 未驗證）。

1. **確認修改檔** `docs/team/demo/A_relay_feedback.patch`（**已更新，請丟棄先前收到的版本**；若已套用舊版，先用舊檔 `git apply -R` 還原再套新版），同意後自行套用提交，或回覆 D 代套。
   - `lamp_optical.hpp`：新增燈旁獨立回饋模式。現行寫法要求環境光也有效，所以拔環境光後約 5 秒會誤鎖燈，拍不到備援開燈。預設關閉，既有行為與 46 項測試不變。
   - 新增 `esp32_relay_output.hpp` 及 42 項測試。新版多了 `release()`，把 GPIO25 改為高阻且不再驅動。測試替身 `Arduino.h` 補上 `INPUT`。
   - 套用：`git apply docs/team/demo/A_relay_feedback.patch`。回退：同指令加 `-R`。
2. **繼電器**：A 12/22 已實測（A 回報，D 未驗證）。

   | 項目 | 結果 |
   |---|---|
   | 模組 | TONGLING JQC-3FF-S-Z，5 VDC，可選高低電位觸發 |
   | 跳帽 L | GPIO25 輸出 HIGH（3.3 V）無法關閉，一上電就亮。**不可使用** |
   | 跳帽 H | GPIO25 HIGH 亮、LOW 滅，開機為滅。**展示版只用 H** |
   | LED | 串 330 Ω，接 COM 與 NO |

   - 設定固定為 `relay_active_low=false`，填 `true` 會被拒絕建置。
   - **每次上電前先看跳帽在 H**，建議拍照留存。程式讀不到跳帽位置，誤插 L 時一上電就會亮，請立即斷電。
   - **還缺：IN 空接電壓**。跳帽在 H、模組供 5 V、IN 不接 GPIO25，量 IN 對 GND。應為 0～800 mV，超過就會被拒絕建置。不要改數字湊過，請先看跳帽與接線再重量並回報。沒有實測值時欄位保持空白。
3. **接線**：LED 維持串 330 Ω 接 COM／NO。IN 對 GND 加外部下拉電阻，讓重置與 GPIO25 高阻時維持不動作。驗證：GPIO25 不接、模組供電時，燈必須是滅的。冷上電與按 EN 各至少 10 次，合計 20 次零誤動作（目前只回報「開機為滅」，次數尚未提供）。
4. **燈旁感測器**與 LED 用不透光套管罩在一起，提供拔線、亮燈、熄燈三段 ADC 範圍。熄燈讀值不可到 4095，亮燈讀值要高於拔線讀值。熄燈若飽和，需調整分壓（預估約 100 kΩ 下拉，待實測），目前材料清單沒有這個電阻。
5. **環境光感測器**：拔線最高 ADC、日落後遮光與照光的 ADC。
6. LED 實際電壓與電流，供 R8 功率估算。
7. 上板後加測異常重置（第一輪只接低壓 LED）：確認 `ABNORMAL RESET / LOCKED` 出現後不會開燈，按 EN 才恢復。開啟序列監看可能觸發 EN 而重置並解除鎖定，請先開好監看再測。
8. 板子的 eFuse MAC、土壤探針型號（電阻叉式或電容式 v1.2）、OLED 是否接上。

缺第 2 至 5 項或第 8 項的必填值，設定檢查都不會通過，也產生不出能開燈的建置。

### A 拍攝時注意（獨立驗收找到的現象，程式未改）

- 模擬「光照恢復」請用一般室內燈，讀值要高於 `valid_min`。手電筒直射（A 實測 16～73）會被當成感測故障，燈反而由備援點亮。
- LED 的光不可照到環境光感測器，否則會反覆開關。
- 完全黑暗時讀值若常碰到 4095，可能一直不開燈。請先量黑暗時的讀值，最好穩定低於 4095。
- 拔環境光線要整條拔離。接觸不良或浮接讀值偶爾跳高時，備援可能不會啟動。

## B 要交

1. 每天一份 measured 排程（**12/23 傍晚前先交第一份**，之後 12/24、25、26，備用 27），三日氣象署日出日落齊全，`source` 為 `CWA`，`timestamp` 不晚於發布當下。目前 `sunset/daily.py` 的 `build_schedule` 只允許 simulation，需要 B 補實測路徑。
2. `config_version` 使用 D 指定的 `demo-…`，`boot_id` 為 C 的主機 boot。
3. 門檻照抄 D 工具印出的四個數字。`valid_min` 不可為 0，否則拔線會被當成正常讀值。
4. 交付前 D 執行 `demo_station.py schedule <檔案>` 核對。

## C 要交

1. 展示用獨立資料庫與站台，不混入 A 原板的實測紀錄。
2. 排程發布帳號，ACL 只能寫 `guava/esp01/schedule`。`make_broker.py` 目前沒有這個帳號。
3. 通知改用 `merge.py --d-build node-red/notify/line_test.cjs --boot <裝置 boot>` 重組，保留 D 的子流程 ID。**裝置每次重新上電 boot 都會變，平台可信 boot 與通知都要重組**，拍攝前上電一次後就不要再重置。異常重置後裝置會鎖定並送出 `LAMP_FAULT`，原因 `GUARD_LOCK_RESTORED`，請顯示「異常重置後鎖定」。
4. 事件頁依上表顯示觸發原因。通知結果多了 `trigger` 欄，`status` 為 `LINE_TEST`。
5. Node-RED 啟動時能讀到環境變數 `GUAVA_LINE_TEST_TOKEN`、`GUAVA_LINE_TEST_TO`。由 D 在本機輸入，C 不經手，不寫入檔案。
6. 第二階段：等自動開關和拔線備援實拍通過後再開，要改的項目見 [D_demo_manual_C.md](D_demo_manual_C.md)。

## D 操作

私人設定放在 `.venv/demo/demo.local.json`（已忽略），由 `firmware/board_demo/demo.example.json` 複製後填寫。

```powershell
.\tests\demo\check.ps1
.\.venv\Scripts\python.exe -B tools/demo_station.py check
.\.venv\Scripts\python.exe -B tools/demo_station.py schedule <B 的排程檔>
.\.venv\Scripts\python.exe -B tools/demo_station.py build
```

首次上板預定 12/23 晚上 6:30。`build` 只產生映像與雜湊清單，不上傳。燒錄前要先備份第二塊板的 Flash、確認備份一致，並另行取得核准。

LINE：權杖與收件者只從環境變數讀取。收件者必須是單一使用者 ID，群組會被拒絕。未設定時不連線，結果記 `NOT_CONFIGURED`。每次開機的帳本最多推播 40 次（含重試）。

## 順帶修正的既有問題

`session.hpp` 在開燈失敗並鎖定時，事件仍寫 `lamp_command=ON`，違反契約（BLOCKED 必須為 OFF），平台會整筆拒收，也就收不到「開燈未獲確認」。已改記實際命令，並讓驅動拒絕以 `FAILED/DRIVER_REJECTED` 結案。`d/board` 與整合分支仍有此問題，唯讀站不會開燈，不受影響。

獨立驗收 `d10f4c1` 後再修：繼電器極性交叉檢查與高阻保護、校時倒退、命令時間容差、回饋時限、命令上限、異常重置鎖定。各項都有固定測試，拿掉修正會失敗。

## 未驗證

實板開關與接點、重置誤動作、實際 ADC 門檻、真實排程、Wi-Fi 與 Broker 連線、真實 LINE 送達、看門狗與欠壓重置、GPIO25 高阻時的實際關燈、SNTP 立即重新校時。

對應需求：本版程式直接涵蓋 R3、R4、R6（T02～T05、T08、T09、T16），以及 R1 遙測和 R7 的裝置端介面。老師規定的 R1～R8 仍全部要交，其中 R2、R5 靠 B 的日照比對與三日以上校正（A 原板錄製），R8 靠 C 的時數統計與 A 量的 LED 功率，本版沒有完成它們。回退：停用本分支即可，其他分支未改。

AI 紀錄：Claude Code（Opus 5.6），用途為展示版程式、測試與本文件。關鍵提示為組長 12/22 的展示版核准、三項決定及第二階段手動控制條件。人工複核：待 D 組長填寫。
