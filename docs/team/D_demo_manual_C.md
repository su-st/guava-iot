# 第二階段手動控制：C 的 Dashboard 配合事項

2026-12-22 依獨立驗收更新：命令上限、時間容差、異常重置鎖定。C 不需為這三項改命令格式。

依據 `origin/c/platform` 的 `2591f34`，D 只讀未改。**第一階段（自動開關、拔線備援）實拍通過、組長同意後才啟用。** MQTT 契約 v1.1 欄位不變。

## 必改（不改會無法正常使用）

| # | 位置 | 現況 | 要改成 |
|---|---|---|---|
| 1 | `node-red/ui/build_ui.py` 的 `MKCMD` | ON、OFF 的 `lease_until` 都寫死 600 秒 | ON 改用建置參數（例如 `--manual-on-seconds`），數值照 D 的 `manual_max_s`。超過會被拒絕 `LEASE_LIMIT`。OFF 可維持 600 秒 |
| 2 | 控制卡說明文字 | 「手動租期 10 分鐘」 | 依實際秒數顯示，ON 與 OFF 分開寫 |
| 3 | 啟用方式 | 預設停用 | `build_ui.py --allow-command` 與 `make_broker.py --allow-command` 都要加，兩邊都重產。第一階段都不要加 |
| 4 | 拒絕原因 | 直接顯示英文代碼 | 依下表顯示中文 |
| 5 | 事件頁的觸發原因 | 沒有顯示 | `MANUAL` 顯示「手動」，`MANUAL_ENDED` 顯示「手動（返回自動）」。`CONFIRMED`、`FAILED` 的原因會變成光學結果，要用相同 `event_id` 的第 1 版取觸發原因 |

| ACK `reason` | 顯示文字 |
|---|---|
| `MANUAL_DISABLED` | 裝置尚未開放手動開燈 |
| `NOT_NIGHT` | 目前不是夜間可開燈時段 |
| `LEASE_LIMIT` | 超過手動時限，或本次連續亮燈額度不足，請稍後再試 |
| `AMBIENT_FAULT` | 環境光感測異常，改由備援控制 |
| `MANUAL_OFF_ACTIVE` | 手動關燈中，請先按「返回自動」 |
| `SAFETY_LOCK` | 安全鎖定中，需到現場檢查並重新上電 |
| `TIME` | 裝置時間無效或命令已過期 |
| `NO_SCHEDULE` | 沒有有效的日落排程 |
| `DRIVER` | 裝置拒絕輸出 |
| `LEDGER_FULL` | 本次開機的命令已額滿，不能再手動開燈，關燈與返回自動仍可用 |
| `SEQUENCE`、`ID_CONFLICT`、`POLICY` | 命令未被接受（保留代碼供查） |

## 建議改

1. **ON 按鈕先灰掉並說明原因**，條件為任一成立：裝置離線、`control_strategy` 為 `BLOCKED`、`ambient_health` 不是 `VALID`、`mode` 為 `MANUAL` 且 `lamp_command` 為 `OFF`。這只是提示，最後仍由裝置判斷。OFF 與 AUTO 不要跟著灰掉。
2. 用自己送出的 `lease_until` 顯示手動剩餘時間。到期、換代或 `mode` 變回 `AUTO` 就清掉。
3. 燈本來就亮時按 ON（或本來就滅時按 OFF），燈況沒有變化，裝置**不會產生燈具事件**，只有 ACK 和遙測 `mode=MANUAL`。歷史頁要把命令與 ACK 一起列出，操作紀錄才完整。

## 使用時要知道

- 到期會先關燈回到 AUTO。若仍然夠暗，約 `dark_s` 秒後會由自動重新開燈，原因為「光照」，這是正常行為。
- C 的電腦仍要校時。命令時間最多可比裝置快 2 秒，超過會被拒絕 `TIME`。
- 裝置每次開機最多記錄 128 個命令。額滿後只拒絕 ON（`LEDGER_FULL`），OFF 與 AUTO 仍可用，也不會鎖定。正常重新上電後重新計算。
- 看門狗、當機或欠壓重置後，裝置維持關燈鎖定，所有命令都回 `SAFETY_LOCK`，並送出 `LAMP_FAULT`（原因 `GUARD_LOCK_RESTORED`）。請顯示「異常重置後鎖定，需到現場檢查並重新上電」。
- 裝置重新上電後 boot 會變，可信 boot 與通知流程都要重組。

## 通過條件（C 用模擬站驗證後交 D）

1. ON 命令的租期等於設定秒數，OFF、AUTO 正常。
2. 上表每個原因都顯示中文。
3. 沒加 `--allow-command` 時，按鈕停用且沒有命令送出。
4. 事件頁能看到「手動」和「手動（返回自動）」，並能用 `command_id` 串到命令、ACK 與光學確認。
