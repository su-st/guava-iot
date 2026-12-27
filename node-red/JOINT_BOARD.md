# 實板聯測：同一私人區網直連（板子端與現場操作）

給現場的 A（實板與接線）、D（ESP32 程式與燒錄）、C（Broker 與 Dashboard）照順序做。C 端完整設定見 [STARTUP.md](STARTUP.md) 第 6.2、6.3 節。

本輪範圍：只做**實際感測資料傳輸與 Dashboard 顯示**，燈具保持關閉。燈具控制要等組長確認安全初始化及硬體條件後另行授權；在那之前，Broker 與 Dashboard 都不放行命令。

## 路線

```text
ESP32 ──(同一私人區網 Wi-Fi)──▶ C 電腦 Broker <C 的區網 IP>:1884 ──▶ C 的實測站 http://127.0.0.1:1882/dashboard
```

- 不經 VPN、不經 A 電腦轉接。VPN 轉接方案暫停（見 STARTUP 6.2.1）。
- 1883 只給模擬展示，實體裝置一律連 1884。
- 實際 IP 當天現場用 `ipconfig` 查，**不寫進 GitHub、群組或截圖**。

## 一、前置條件（任何一項不成立就改用第五節備案）

1. 有一個我們能管理的私人區網：自己的路由器或手機熱點。**不用校園／公用 Wi-Fi**，因為它常隔離用戶端、無法確認誰在同一網段。
2. 熱點或路由器要提供 2.4 GHz（ESP32 不支援 5 GHz）。
3. C 電腦與 ESP32 連到同一個網路。C 執行 `ipconfig`，確認 Wi-Fi 介面的 IPv4 是 10.x、172.16–31.x 或 192.168.x。

## 二、C 開 Broker 與實測站（STARTUP 6.2 第 1–6 步、6.3）

1. `make_broker.py --lan-ip <C 的區網 IP>`（**不加** `--allow-command`）。
2. 自設 `esp01-dev`、`guava-platform` 兩組不同的密碼，裝置密碼私下交給 D。
3. 啟動 1884；系統管理員 PowerShell 執行 `powershell -ExecutionPolicy Bypass -File .\node-red\firewall-1884.ps1 -Ip <C 的區網 IP>` 建防火牆規則（位址限定、只放行同網段）；做 6.2 第 6 步的自我檢查：匿名與錯密碼都要被拒，並用同熱點另一台裝置確認連得到 1884（防火牆規則尚未在真實熱點驗證過）。
4. 與 D 確認可信 boot（裝置 boot 由序列印出，帶外交接），寫入 `data/measured/boot.json`，再開實測站（1882）。

## 三、D 設定 ESP32（A 協助核對接線）

- 依 D 的上板前停止條件與燒錄程序執行（docs/team/D_bench_acceptance.md），本文件不重複燒錄步驟。
- Broker：主機 `<C 的區網 IP>`、Port `1884`、帳號 `esp01-dev`、密碼另傳、MQTT 3.1.1、topic 根 `guava/esp01/`。帳密不嵌入 URI，不進 Git。
- 只用唯讀採集（station_read），燈具輸出保持隔離。

## 四、現場核對順序

1. ESP32 上電，序列確認 wifi=1、時間有效，兩次 SUBACK 後 mqtt=1。
2. C 的 Dashboard「設備診斷」：ESP32 裝置顯示「上線」、開機 ID 與 boot.json 相同、拒收訊息為「無」。
3. 「總覽」橫幅顯示「實測資料」，遮擋光敏時 ADC 數值有對應變化，對照序列輸出的 raw 與時間。
4. C 唯讀查 SQLite（STARTUP 6.3 第 4 步）：只可出現 `measured`。
5. 斷線復原時看「資料缺口（本次開機）」：OUTBOX_GAP、RECONCILE 會記成本次開機曾發生，換代才清除。
6. 燈控按鈕應為灰色、無法按下。

## 五、備案

- 區網條件不成立、連不上或任何停止條件出現：不接網路，D／A 改用**序列資料錄製**保留實驗數據（原始序列只存本機私人目錄）。
- 課堂檢核展示改用模擬版：C 執行 `.\node-red\start.ps1`（1880／1883），簡報保留模擬截圖。

## 六、測完一定要收

1. C 先關掉 1884 Broker 視窗，再以系統管理員執行 `powershell -ExecutionPolicy Bypass -File .\node-red\firewall-1884.ps1 -Remove`（刪規則 `guava-measured-1884` 並確認 1884 已無監聽）。規則關視窗、重開機都不會消失，不可省略。
2. 實測資料庫、boot.json、序列紀錄只存本機私人目錄，不上傳。
3. 之後若不再聯測，C 用 `mosquitto_passwd -D` 刪除兩個帳號，或直接刪掉 `config/mosquitto-measured.passwd`。

卡住時把畫面截圖給 C、D，**先遮掉密碼與 IP**。
