# Windows 11 GitHub 新手協作

D 先建立經授權的私有儲存庫並整理乾淨首版。下列是之後的操作說明，本階段沒有推送。Git for Windows 2.x，先在 GitHub 接受邀請。使用自己的登入與憑證管理工具，不把密鑰放在 URL。已有工作目錄不要在裡面再次 clone。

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
