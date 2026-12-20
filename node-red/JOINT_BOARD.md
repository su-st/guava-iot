# 實板聯測：板子端（A）連線步驟

給保管 ESP32 實板的人（A）照順序做；板上程式由 D 協助。C 端設定見 [STARTUP.md](STARTUP.md) 第 6.2、6.2.1 節。
組長 2026-12-20 同意本次聯測例外：只限我們能管理的私人網路，帳號密碼與 topic 權限都要開，測完關閉。

## 路線

```text
ESP32 ──(A 家 Wi-Fi)──▶ A 電腦的 Mosquitto ──(Radmin VPN，帳密)──▶ C 電腦 Broker 26.190.244.173:1884 ──▶ C 的網頁
```

- ESP32 不能裝 Radmin，所以由 A 的電腦轉接。
- 只轉兩組 topic：`guava/sim/esp01/#`（軟體聯測）、`guava/esp01/#`（實測，等 D 更新契約後才用）。其他 topic 不會送出去。
- 密碼由 C 私下給，**不要放 GitHub、群組或截圖**。

## 一、加入 Radmin（現在就能做）

1. 打開 Radmin VPN →「加入網路」，輸入 C 私下給的網路名稱與密碼。
2. 在清單對 C 的電腦按右鍵 →「Ping」，有回應就是通了。
3. 把你的 Radmin IP（26.x.x.x）告訴 C；C 的防火牆只放行這一個 IP。

## 二、安裝 Mosquitto（現在就能做）

```powershell
winget install EclipseFoundation.Mosquitto
ipconfig
```

記下 Wi-Fi 介面的 IPv4 位址（例如 192.168.x.x），下面寫成 `<A 的 Wi-Fi IP>`。ESP32 之後連這個位址。

## 三、設定檔（聯測前做）

1. 建資料夾與帳號密碼檔（提示輸入時，輸入 C 給的密碼兩次）：
   ```powershell
   New-Item -ItemType Directory -Force C:\guava-joint
   & "C:\Program Files\mosquitto\mosquitto_passwd.exe" -c C:\guava-joint\passwd esp32
   ```
2. 建立 `C:\guava-joint\a.conf`，`<…>` 換成實際值：
   ```text
   listener 1883 127.0.0.1
   listener 1883 <A 的 Wi-Fi IP>
   allow_anonymous false
   password_file C:\guava-joint\passwd
   persistence false

   connection guava-c
   address 26.190.244.173:1884
   remote_username esp32
   remote_password <C 給的密碼>
   remote_clientid guava-bridge-a
   bridge_protocol_version mqttv311
   try_private true
   cleansession true
   topic guava/esp01/# both 1
   topic guava/sim/esp01/# both 1
   ```
   不要用 `0.0.0.0`；不要開匿名。
3. 以**系統管理員**開 PowerShell，只對同一個 Wi-Fi 網段開 1883，讓 ESP32 連得進來：
   ```powershell
   New-NetFirewallRule -DisplayName "guava-joint-a-1883" -Direction Inbound -Action Allow -Protocol TCP -LocalPort 1883 `
     -LocalAddress <A 的 Wi-Fi IP> -RemoteAddress LocalSubnet -Program "C:\Program Files\mosquitto\mosquitto.exe"
   ```

## 四、聯測當天

1. 群組先說一聲，等 C 回「1884 已開」。
2. 啟動轉接，視窗不要關：
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto.exe" -c C:\guava-joint\a.conf -v
   ```
   出現 `Connecting bridge guava-c`、沒有 `refused` 就是連上 C。若顯示位址已被使用，把設定檔兩個 `1883` 改成 `1885`，並告訴 D（ESP32 要跟著改）。
3. **先不接板子**，送一則測試訊息，C 收到 `hello` 就代表整條路通：
   ```powershell
   & "C:\Program Files\mosquitto\mosquitto_pub.exe" -h 127.0.0.1 -p 1883 -u esp32 -P <密碼> -t guava/sim/esp01/test -m hello
   ```
4. ESP32 設定（D 協助）：Broker `<A 的 Wi-Fi IP>`、Port `1883`、帳號 `esp32`、同一組密碼；topic 先用 `guava/sim/esp01/`。
5. 板子開機後，C 的網頁「設備診斷」顯示上線。C 從網頁按開燈／關燈，A 現場確認燈真的亮或滅，兩邊對時間。

## 五、測完一定要收

1. 關掉第四步的 Mosquitto 視窗。
2. 系統管理員 PowerShell：
   ```powershell
   Remove-NetFirewallRule -DisplayName "guava-joint-a-1883"
   ```
3. 告訴 C 已結束；C 會關 1884 與防火牆規則。`C:\guava-joint` 裡有密碼，聯測全部結束後刪除。

## 卡住時

| 現象 | 可能原因 |
|---|---|
| Radmin Ping 不到 C | 不在同一個 Radmin 網路，或 C 的電腦沒開 |
| 視窗出現 `refused` / `not authorised` | 密碼打錯，或 C 的 1884 還沒開 |
| 視窗一直 `Connecting bridge`，沒有下文 | C 的防火牆還沒放行你的 Radmin IP |
| 測試訊息 C 收不到 | topic 打錯（要 `guava/sim/esp01/` 開頭） |
| ESP32 連不上 A 的 Mosquitto | Wi-Fi IP 填錯、防火牆規則沒建、板子跟電腦不在同一個 Wi-Fi |

卡住時把視窗畫面截圖給 C、D（**先遮掉密碼**）。

驗證紀錄（C，2026-12-20）：以本機三個位址模擬 A／C 兩端，匿名連 A 被拒、esp32 帳密送出的測試訊息經轉接送達 C、C 的命令回到 A 端、其他 topic 不轉。
