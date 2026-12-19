# C 平台 Dashboard 設計規範 v0.1

適用：Node-RED Dashboard 2.0（Vue 3.5＋Vuetify 3.11）的 `ui-template` 卡片。只用內建 MDI 圖示與系統字體，不加套件，離線可用。

## 1. 使用者與資訊層級

管理者傍晚到夜間用手機或電腦確認「燈有沒有真的亮、系統可不可信」。

| 層級 | 回答的問題 | 位置 |
|---|---|---|
| 第一層 | 燈實際亮了嗎？系統安全可用嗎？裝置在線嗎？ | 頂部狀態列，四格 |
| 第二層 | 為什麼是這個狀態：各感測值與其有效性、命令進度 | 環境感測卡、燈具控制卡 |
| 第三層 | 歷史、趨勢、事件、校正 | 之後的分頁（尚未實作） |

## 1.1 頁面架構（v0.3）

參考 GPT 概念稿的分頁與視覺，內容與規則以契約為準。左側深綠側欄固定，手機收成選單。

| 頁 | 內容 | 資料來源 |
|---|---|---|
| 總覽 | 第一層狀態列、環境感測、燈具控制、最近 5 筆紀錄 | telemetry、status、ack |
| 環境監控 | 六項數值格、逐來源健康（LDR-A、LDR-B、DHT、土壤、時鐘、排程、照度模型） | telemetry |
| 燈具控制 | 四步命令進度（送出、ACK、燈旁回饋、結果判定）、命令紀錄 10 筆、判定規則 | ack、telemetry |
| 日照排程 | 排程版本、來源、期限、三日日出日落、日落校正；未收到時顯示空狀態 | schedule |
| 歷史紀錄 | 資料庫查詢（類型、時間範圍、筆數）與 CSV 下載；本次啟動後記憶體紀錄 50 筆 | SQLite（唯讀）、平台狀態 |
| 節能估算 | 每夜 12 h 比較、確認亮與命令推估分欄、缺口列範圍、每日累計；無功率只給時數，假設功率標「假設」 | SQLite（唯讀）、LAMP_POWER_W |
| 設備診斷 | MQTT 連線、入庫程式、裝置、資料庫寫入、拒收、時鐘 | 節點狀態、入庫結果 |

不採用概念稿的：照度顯示 lx、自動模式擋手動命令、撥動開關、寫死的趨勢圖與數字、9–11px 字級。

## 2. 色彩 token

品牌色沿用 PPT 版型的芭樂葉綠，只用在標題列與主要按鈕；狀態一律用語意色，不拿品牌綠當「正常」。

| token | 值 | 用途 |
|---|---|---|
| brand | `#475844` | 標題列、主要按鈕 |
| bg | `#F6F5EF` | 頁面底色 |
| surface | `#FFFFFF` | 卡片 |
| tile | `#F1F0E8` | 卡內數值格 |
| text | `#1F2A1D` | 主要文字（對 surface 對比 > 12:1） |
| text-2 | `#5B6352` | 次要文字（對 surface 約 6:1） |
| line | `#DEDCCA` | 邊框 |

狀態色（文字色／底色／MDI 圖示／文字標籤，四者一起出現，不只靠顏色）：

| 狀態 | 文字 | 底 | 圖示 | 對應資料 |
|---|---|---|---|---|
| ok 已確認 | `#1E6B2A` | `#E2F1E3` | mdi-check-circle | VALID、APPLIED、回饋與要求一致 |
| pending 等待中 | `#7A5A00` | `#FFF2CC` | mdi-timer-sand | SENT、ACCEPTED、PENDING、RECOVERING |
| warn 注意 | `#9A4A00` | `#FDE6CF` | mdi-alert | SUSPECT、STALE、HOLD、S0、資料逾 60 秒 |
| error 錯誤／鎖定 | `#A1201A` | `#FBE0DE` | mdi-alert-octagon | INVALID、BLOCKED、REJECTED、FAILED、逾時、要求與回饋不一致 |
| unknown 未知／離線 | `#4F5450` | `#E9E9E5` | mdi-help-circle-outline | MISSING、UNKNOWN、尚無資料、離線 |
| sim 模擬 | `#6B4E00` | `#FFF3CD` | mdi-flask-outline | data_source = simulation |

### 深色主題

右上角主題鈕循環切換：跟隨系統 → 淺色 → 深色；選擇存在瀏覽器 localStorage（`gx-theme`），預設跟隨系統。深色採 Google 式中性灰，不用深綠底。所有顏色都寫成 CSS 變數 `--gx-*`，元件內不寫死色碼。

| token | 淺色 | 深色 |
|---|---|---|
| bg | `#F4F5EF` | `#202124` |
| surface | `#FFFFFF` | `#292A2D` |
| tile | `#F1F0E8` | `#303134` |
| text | `#1F2A1D` | `#E8EAED` |
| text-2 | `#5B6352` | `#9AA0A6` |
| line | `#DEDCCA` | `#3C4043` |
| 標題列 | `#475844` | `#303134` |
| 主要按鈕 | `#475844` 白字 | `#81C995` 深字 `#202124` |
| ok／pending／warn／error／unknown | 見上表 | `#81C995`／`#FDD663`／`#FCAD70`／`#F28B82`／`#BDC1C6`，底色為同色 12–16% 透明 |

## 3. 字體與尺寸

- 字體：`"Microsoft JhengHei", "Noto Sans TC", system-ui, sans-serif`（系統內建，不連外）
- 數值：`font-variant-numeric: tabular-nums`，避免跳動
- 字級：卡片標題 16／600、主要數值 24／600、第一層狀態 20／700、標籤 13／500、輔助 12
- 間距：4 的倍數，卡內 12、格與格 8、卡與卡 12
- 圓角：格 6、卡 8（不用大圓角）；不用陰影、毛玻璃、漸層

## 4. 元件與狀態

| 元件 | 必要狀態 |
|---|---|
| 狀態格（第一層） | ok／warn／error／unknown＋說明一行 |
| 數值格 | 數值＋單位、健康標籤、資料年齡；無資料顯示「未知」不補 0 |
| 健康標籤 | 六種 health 各有中文：有效、可疑、過期、缺失、無效、恢復中 |
| 命令進度 | 三步：要求已送出 → 裝置回應（ACK）→ 燈旁回饋確認；每步 ok／pending／error／未開始 |
| 控制按鈕 | 等待回應期間停用並顯示進度，避免重複送出；高度 ≥ 44px |
| 模擬標示 | 頂部橫幅「模擬資料，非實測」，只要任何資料為 simulation 就顯示 |

## 5. 互動

- 狀態變化只用顏色與文字切換，過渡 150ms；`prefers-reduced-motion` 時不動畫
- 按鈕送出後不改燈狀態，只顯示命令進度；燈狀態只來自 telemetry／ack 的 lamp_feedback
- 錯誤說明要寫原因與下一步（例：逾時未確認 → 「請查看裝置連線後再試，系統不會自動反向操作」）

## 6. 響應式

Dashboard grid 12 欄：桌面兩欄（感測 6＋控制 6），平板以下改單欄，第一層狀態列手機改 2×2。測試寬度 1440、768、390。

## 7. 不採用的建議與理由

- 純黑 OLED 主題當預設：與全組 PPT 淺色版型不一致，白天在果園看手機也較難讀；改為可切換的中性灰深色
- Cinzel／Josefin Sans：無繁中字形、需連 Google Fonts，違反離線要求
- React 系工具（shadcn/ui、Radix、Sonner）：與 Dashboard 2.0 的 Vue 不相容
