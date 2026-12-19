# C 平台本機啟動：在專案根目錄執行 .\node-red\start.ps1
# - 只監聽 127.0.0.1:1880，不開放區網，不改防火牆
# - 以 flows.json 的副本執行，編輯器部署不會覆蓋 repo 檔案；要保留修改請匯出後改 platform.json 再跑 merge.py
# - 需先完成 README 的 .venv 與 Node-RED 安裝，並啟動本機 Mosquitto
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
$run = Join-Path $root ".venv\nr-run"
New-Item -ItemType Directory -Force $run | Out-Null
Copy-Item (Join-Path $root "node-red\flows.json") (Join-Path $run "flows.json") -Force
@"
module.exports = {
  uiHost: "127.0.0.1",
  uiPort: 1880,
  flowFile: "flows.json",
  credentialSecret: false,
  externalModules: { autoInstall: false, palette: { allowInstall: false } },
  functionExternalModules: false
};
"@ | Set-Content (Join-Path $run "settings.js") -Encoding utf8
node (Join-Path $root ".venv\nr\node_modules\node-red\red.js") --userDir $run --settings (Join-Path $run "settings.js")
