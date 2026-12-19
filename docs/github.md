# Windows 11 GitHub 新手協作

本專案預定使用公開儲存庫 guava-iot。任何人都能讀取公開分支和歷史紀錄，組員須接受邀請才能直接推送自己的分支。以下操作使用 Git for Windows 2.x。使用自己的登入與憑證管理工具，不把密鑰放在 URL。已有工作目錄不要在裡面再次 clone。

## 公開與私存

|公開前確認|只在本機或課程指定管道保存|
|---|---|
|原始碼、測試、介面、去識別技術文件、空白設定範本、合成資料|原規格、老師資料、姓名、學號、信箱、簽名、個人 AI 紀錄、私人分享連結、作業 ZIP|
|抽去憑證的 Node-RED 流程、以 A～D 表示的分工|Wi-Fi、Broker、API 金鑰、LINE ID、真實座標、原始 CSV、資料庫、照片、錄影、截圖及中繼資料|

將私人附件放在專案外或本機 private/；這個目錄只由 Git 忽略，沒有加密。不要把內容填進已追蹤的 README、設定範本或模擬檔。原始實測留 data/measured/，提交作業走老師指定管道。需要公開圖片時先去識別，再由 D 逐檔審核例外。

每人先在 GitHub 的 Settings → Emails 找到自己的 noreply 位址，以 git config --local user.email 設定，並檢查 git config user.name 是否為願意公開的名稱。每次只加入指定路徑，檢查 git diff --cached 和 git status --short。推送前檢查所有待推提交的作者、訊息及內容。忽略規則不會移除既有追蹤與歷史紀錄。不要在 PR、Issue 或 Actions 日誌貼私人資料。

## 取得程式與提交

```powershell
git clone https://github.com/OWNER/guava-iot.git
Set-Location guava-iot
git status
git switch main
git pull --ff-only origin main
git switch -c a/mock-feedback
```

OWNER 換為實際帳號。每項任務開短分支，例如 b/daily、c/history、d/core。先確認工作樹乾淨，修改自己的檔案後跑 README 測試。

```powershell
git diff
git add firmware/guava_controller/src/drivers/mock.hpp
git diff --cached
git status --short
git commit -m "A R6 補充模擬回饋測試"
git push -u origin a/mock-feedback
```

在 GitHub 選 Compare & pull request，base 為 main。附契約版本、R/T、測試結果、限制和證據，請 D 及介面消費者審查。合併前先同步，遇衝突時依下列步驟。

```powershell
git fetch origin
git merge origin/main
git status
```

若有衝突，聯絡檔案所有人，逐段處理衝突標記，保留雙方必要行為，重新測試後 git add 指定檔案、git commit、git push。無法判定且合併中可 git merge --abort。不要強推、整檔選邊或刪掉測試。流程 JSON 由 C 重匯合併，契約由 D 處理。

D 核對後在 PR 選合併，其他人切回 main 執行 git pull --ff-only origin main。確認遠端已合併再清理完成的分支。發現金鑰外洩立即停用換發並通知 D。
