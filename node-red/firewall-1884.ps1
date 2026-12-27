# 實測 Broker 1884 的防火牆規則（STARTUP.md 第 6.2 節第 5、8 步）
# - 只能由 C 本人以系統管理員身分執行；AI 不代為執行（AGENTS.md）
# - 規則只放行：Wi-Fi 那張網卡的指定 IP、TCP 1884、同網段來源、mosquitto.exe
# 用法（專案根目錄，系統管理員 PowerShell）：
#   加規則：  .\node-red\firewall-1884.ps1 -Ip <C 的區網 IP>
#   Radmin：  .\node-red\firewall-1884.ps1 -Ip <本機 Radmin IP 26.x> -Peer <A 的 Radmin IP 26.x>
#             （只放行 A 那一個 IP；搭配 make_broker.py --radmin）
#   測完刪：  .\node-red\firewall-1884.ps1 -Remove
param(
    [string]$Ip,
    [string]$Peer,
    [switch]$Remove
)
$ErrorActionPreference = "Stop"
$RuleName = "guava-measured-1884"
$Port = 1884
$Mosq = "C:\Program Files\mosquitto\mosquitto.exe"

function Stop-WithError([string]$msg) {
    Write-Host "錯誤：$msg" -ForegroundColor Red
    exit 1
}

# 1. 必須是系統管理員
$principal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    Stop-WithError "請用「以系統管理員身分執行」開 PowerShell 再跑一次。"
}

# 2. 刪除模式：測完收尾
if ($Remove) {
    $old = Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue
    if ($old) {
        Remove-NetFirewallRule -DisplayName $RuleName
        Write-Host "已刪除防火牆規則 $RuleName" -ForegroundColor Green
    } else {
        Write-Host "沒有找到規則 $RuleName（可能已刪過）"
    }
    $listen = netstat -ano | Select-String ":$Port\s"
    if ($listen) {
        Write-Host "注意：$Port 仍在監聽，請先關掉 Broker 視窗：" -ForegroundColor Yellow
        $listen | ForEach-Object { Write-Host "  $_" }
    } else {
        Write-Host "$Port 已無監聽，收尾完成。" -ForegroundColor Green
    }
    exit 0
}

# 3. 檢查 IP：必須是私人區網 IPv4
if (-not $Ip) { Stop-WithError "請用 -Ip 指定本機區網 IP（ipconfig 查 Wi-Fi 介面的 IPv4）。" }
$addr = $null
if (-not [System.Net.IPAddress]::TryParse($Ip, [ref]$addr) -or
    $addr.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork) {
    Stop-WithError "$Ip 不是有效的 IPv4。"
}
$b = $addr.GetAddressBytes()
$private = ($b[0] -eq 10) -or ($b[0] -eq 172 -and $b[1] -ge 16 -and $b[1] -le 31) -or ($b[0] -eq 192 -and $b[1] -eq 168)
$Remote = "LocalSubnet"
if ($Peer) {
    # Radmin 模式：本機與 A 都必須是 26.x，來源只放行 A 一個 IP
    $pa = $null
    if (-not [System.Net.IPAddress]::TryParse($Peer, [ref]$pa) -or $pa.GetAddressBytes()[0] -ne 26 -or $b[0] -ne 26) {
        Stop-WithError "-Peer 模式時 -Ip 與 -Peer 都必須是 Radmin IP（26.x）。"
    }
    if ($Peer -eq $Ip) { Stop-WithError "-Peer 要填 A 電腦的 Radmin IP，不是本機。" }
    $Remote = $Peer
    $private = $true
}
if (-not $private) {
    Stop-WithError "$Ip 不是私人區網位址（只收 10.x、172.16–31.x、192.168.x；不可用 0.0.0.0、VPN 或公網位址）。"
}

# 4. 這個 IP 必須真的在本機某張網卡上，且不是 VPN 網卡
$nic = Get-NetIPAddress -IPAddress $Ip -AddressFamily IPv4 -ErrorAction SilentlyContinue
if (-not $nic) { Stop-WithError "本機沒有 $Ip 這個位址。請先連上當天熱點，再用 ipconfig 重查。" }
$alias = $nic.InterfaceAlias
if ($Peer) {
    if ($alias -notmatch "Radmin") { Stop-WithError "$Ip 在「$alias」，不是 Radmin 網卡。" }
} elseif ($alias -match "Radmin|VPN|Tailscale|ZeroTier|Hamachi|WireGuard") {
    Stop-WithError "$Ip 在「$alias」，看起來是 VPN 網卡。請改用 Wi-Fi 介面的 IPv4。"
}
Write-Host "網卡：$alias   IP：$Ip"

# 5. mosquitto.exe 必須存在
if (-not (Test-Path $Mosq)) { Stop-WithError "找不到 $Mosq，請先安裝 Mosquitto 2.x。" }

# 6. Broker 設定要監聽同一個 IP（只警告，不阻擋）
$conf = Join-Path (Split-Path $PSScriptRoot -Parent) "config\mosquitto-measured.conf"
if (Test-Path $conf) {
    if (-not (Select-String -Path $conf -Pattern "^listener $Port $([regex]::Escape($Ip))$" -Quiet)) {
        Write-Host "注意：$conf 沒有監聽 $Ip。IP 換過的話請重跑 make_broker.py --lan-ip $Ip 並重開 Broker。" -ForegroundColor Yellow
    }
} else {
    Write-Host "注意：這份專案沒有 $conf（Broker 若在別的資料夾執行可忽略）。" -ForegroundColor Yellow
}

# 7. 舊規則先刪掉（IP 每次可能不同），再加新規則
if (Get-NetFirewallRule -DisplayName $RuleName -ErrorAction SilentlyContinue) {
    Remove-NetFirewallRule -DisplayName $RuleName
    Write-Host "已刪除舊規則 $RuleName"
}
New-NetFirewallRule -DisplayName $RuleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $Port `
    -LocalAddress $Ip -RemoteAddress $Remote -Program $Mosq | Out-Null

# 8. 立刻讀回確認
$rule = Get-NetFirewallRule -DisplayName $RuleName
$af = $rule | Get-NetFirewallAddressFilter
$pf = $rule | Get-NetFirewallPortFilter
$ap = $rule | Get-NetFirewallApplicationFilter
Write-Host ""
Write-Host "規則已建立，讀回內容：" -ForegroundColor Green
Write-Host "  名稱      $($rule.DisplayName)"
Write-Host "  啟用      $($rule.Enabled)   方向 $($rule.Direction)   動作 $($rule.Action)"
Write-Host "  協定/Port $($pf.Protocol) $($pf.LocalPort)"
Write-Host "  本機位址  $($af.LocalAddress)"
Write-Host "  來源位址  $($af.RemoteAddress)"
Write-Host "  程式      $($ap.Program)"
$ok = ($rule.Enabled -eq "True") -and ($pf.LocalPort -eq "$Port") -and ($af.LocalAddress -eq $Ip) -and ($af.RemoteAddress -eq $Remote)
if (-not $ok) { Stop-WithError "讀回內容與預期不符，請截圖（先遮 IP）給 C 檢查。" }

Write-Host ""
Write-Host "下一步：STARTUP.md 6.2 第 6 步自我檢查；再用同熱點的另一台裝置確認連得到 ${Ip}:$Port。（Radmin 模式：請 A 啟動 bridge，看 Broker 視窗出現 a-bridge 連線）"
Write-Host "測完：關 Broker 視窗後執行 .\node-red\firewall-1884.ps1 -Remove"
