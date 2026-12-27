芭樂園自然光採集｜A 組 Windows 電腦備案
適用第一塊板的 A_Hardware_Bench，115200 baud。僅接收，不發送控制命令、不燒錄。
需要 Windows 和 Python 3.8 以上。此原始碼交接版不附第三方 vendor；第一次使用請在目前 Python 環境安裝依賴：python -m pip install -r requirements.txt（安裝需網路；錄製可離線）。

1. 先拔掉備用板。用資料線接第一塊板，保持原程式，確認燈具熄滅、感測器接牢、環境光模組位置固定，避免人影和人工光。核對電腦日期及台灣時區，接上筆電電源並暫停自動睡眠。
2. 關閉 Arduino 序列監控及其他錄製視窗。雙擊 Start.cmd，輸入剛出現的 COM 編號。若無法啟動，可在解壓後的程式資料夾開 PowerShell，執行 python -B .\record.py
3. 選 1 試錄。60 秒後預期約 60 筆，檢查 AMB、CMD、時間間隔、燈是否真的關閉。短暫遮住環境光敏再移開，確認 AMB 有反應。正式量測時不要遮。
4. 15:50 前完成試錄，建議 15:55 選 2 開始，記下正式起點 16:00。視窗保持開啟，按英文字母 Q 停止。每次使用 logs 下的新資料夾，test 和 field 分開。收工後備份整個資料夾，確認有首尾紀錄。結束前避免用 Excel 開著紀錄檔。
5. light.csv 每行一筆，time_local 為電腦接收時間含時區，mono_ms 為板子運轉毫秒，segment 隨重連或時間倒退增加。ambient_adc 與 lamp_adc 為原始 ADC，未反轉、未校正成 lux。raw.txt 留存逐行文字，events.txt 記錄開始、停錄、重連、時間異常等。此 CSV 為現場採集用，非正式匯入契約。
6. flags 的 OK 只表示無列出的警示。FB UNKNOWN 不能證明熄燈。CMD_ON 或 FB_ON 需確認是否受燈光干擾。CHECK_AMB 要檢查環境光接線與數值，VALID 仍可能浮接。土壤 SUSPECT 不會捨棄光照行。GAP、CLOCK_BACK、DUPLICATE 代表時間間隔偏大、倒退、重複。
7. FORMAT 或 0 筆先確認板子及程式。SERIAL_ERROR 每 3 秒嘗試原埠，若埠號改變，按 Q 後重新啟動並選新埠。GAP 超過 5 秒表示沒有符合格式的行，若一直沒恢復，檢查電源與線材並重新啟動錄製。中斷期間沒有資料可補。開啟序列埠可能讓板子重啟，確認燈具狀態。
