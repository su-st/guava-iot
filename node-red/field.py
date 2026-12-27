"""現場實測的快速設定工具（C 用）。不顯示密碼、不改防火牆、不開放燈控。

用法（專案根目錄，依順序）：
  .venv\\Scripts\\python.exe node-red/field.py prep [--ip 本機IP]        查 IP、產生 Broker 設定，印出接著要貼的指令
  .venv\\Scripts\\python.exe node-red/field.py check --ip 本機IP          Broker 開好後自我檢查
  .venv\\Scripts\\python.exe node-red/field.py boot dev-… 填 boot.json；第一次會同時產生實測網頁
  .venv\\Scripts\\python.exe node-red/field.py schedule 檔案 核對 B 的排程，通過才發布並讀回比對
  .venv\\Scripts\\python.exe node-red/field.py data                       看實測資料庫收到什麼
板子每次重新上電 boot 都會變：再跑一次 boot 即可，網頁不用重開。Broker 重開後要再跑一次 schedule。
"""
import argparse, json, os, re, sqlite3, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
MOSQ = Path("C:/Program Files/mosquitto")
TOPIC = "guava/esp01/"
VPN = re.compile(r"Radmin|VPN|Tailscale|ZeroTier|Hamachi|WireGuard|Loopback", re.I)


def stop(text):
    raise SystemExit("停止：" + text)


def secret(path, user):
    m = re.search(re.escape(user) + r"\s+密碼\s*(\S+)", Path(path).read_text(encoding="utf-8-sig"))
    return m.group(1) if m else stop(f"密碼檔沒有 {user}")


def client(exe, host, port, user, pw, *args):
    auth = ["-u", user, "-P", pw] if user else []
    return subprocess.run([str(MOSQ / exe), "-h", host, "-p", str(port), *auth, *args], capture_output=True, text=True, encoding="utf8")


def addresses():
    """可用的私人 IPv4：排除 VPN、loopback 與沒連線的 169.254。"""
    out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
                          "Get-NetIPAddress -AddressFamily IPv4 | ForEach-Object { $_.IPAddress + '|' + $_.InterfaceAlias }"],
                         capture_output=True, text=True, encoding="utf8").stdout
    rows = [l.strip().split("|", 1) for l in out.splitlines() if "|" in l]
    ok = re.compile(r"^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)")
    return [(ip, nic) for ip, nic in rows if ok.match(ip) and not VPN.search(nic)]


def prep(a):
    ip = a.ip
    if not ip:
        found = addresses()
        for x, nic in found:
            print(f"  {x}  （{nic}）")
        if len(found) != 1:
            stop("找到不只一個 IP，請用 --ip 指定跟板子同一個網路的那個" if found else "沒有可用的 IP，請先連上熱點或數據機")
        ip = found[0][0]
    p = subprocess.run([sys.executable, "node-red/ui/make_broker.py", "--lan-ip", ip, "--port", str(a.port), "--out", a.config],
                       cwd=ROOT, capture_output=True, text=True, encoding="utf8")
    if p.returncode:
        stop(p.stderr.strip().splitlines()[-1])
    have = {l.split(":")[0] for l in (Path(a.config) / "mosquitto-measured.passwd").read_text().splitlines() if l}
    if miss := {"esp01-dev", "guava-platform", "guava-scheduler"} - have:
        stop("密碼檔缺少帳號：" + "、".join(sorted(miss)))
    print(f"""Broker 設定已產生，IP {ip}，燈控未開放。
1) 一般 PowerShell 開 Broker，視窗整晚不要關（已經開著的要先 Ctrl+C）：
   cd {ROOT}
   & "{MOSQ}\\mosquitto.exe" -c config\\mosquitto-measured.conf -v
2) 系統管理員 PowerShell 開防火牆：
   cd {ROOT}
   powershell -ExecutionPolicy Bypass -File .\\node-red\\firewall-1884.ps1 -Ip {ip}
3) 私下給組長：broker = mqtt://{ip}:{a.port}，帳號 esp01-dev，密碼在你的密碼檔
4) 接著自我檢查：field.py check --ip {ip}""")


def check(a):
    if not a.ip:
        stop("請加 --ip")
    pw = {u: secret(a.secrets, u) for u in ("esp01-dev", "guava-platform", "guava-scheduler")}
    probe = lambda host, user, p: client("mosquitto_sub.exe", host, a.port, user, p, "-t", TOPIC + "status", "-E").returncode == 0
    if not probe(a.ip, "esp01-dev", pw["esp01-dev"]):       # 連不上時，後面的「被拒絕」沒有意義
        stop("板子帳號連不上：確認 Broker 視窗開著、設定檔 IP 相同、密碼檔沒改過")
    tests = [("匿名被拒絕", not probe(a.ip, None, None)), ("錯誤密碼被拒絕", not probe(a.ip, "esp01-dev", "wrong")),
             ("板子帳號可登入（用對外 IP）", probe(a.ip, "esp01-dev", pw["esp01-dev"])),
             ("網頁帳號可登入（本機）", probe("127.0.0.1", "guava-platform", pw["guava-platform"])),
             ("排程帳號可登入（本機）", probe("127.0.0.1", "guava-scheduler", pw["guava-scheduler"]))]
    for name, ok in tests:
        print(("  通過  " if ok else "  失敗  ") + name)
    if not all(ok for _, ok in tests):
        stop("有項目沒過，先不要接板子")
    print("Broker 正常。防火牆是否放行，仍要用另一台裝置連看看。")


def boot(a):
    from contracts.v1.validate import SIM
    if not re.fullmatch(r"dev-[0-9a-f]{32}", a.value):
        stop("boot 格式應為 dev- 加 32 個十六進位字元，請從序列監看視窗複製")
    if not a.host or a.host in (SIM["host_boot"], SIM["device_boot"], a.value):
        stop("請用 --host 填主機代號，要和韌體、排程一致")
    f = Path(a.data) / "boot.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps({"device_boot": a.value, "host_boot": a.host}), encoding="utf8")
    os.replace(tmp, f)                              # 原子替換，入庫程式不會讀到半份
    print(f"已寫入 {f}")
    flows = Path(a.site) / "flows.json"
    if not flows.exists():
        stop(f"沒有實測站 {a.site}，先照 STARTUP 6.3 執行 make_site.py")
    ready = any(n["type"] == "daemon" and "--source measured" in n.get("args", "") for n in json.loads(flows.read_text(encoding="utf8")))
    if ready and not a.rebuild:
        print("網頁已是實測版，會自動換用新的 boot，不用重開。")
        return
    p = subprocess.run([sys.executable, "node-red/ui/build_ui.py", str(flows), "--source", "measured", "--boot-file", f.as_posix(),
                        "--db", (Path(a.data) / "platform.sqlite").as_posix()], cwd=ROOT, capture_output=True, text=True, encoding="utf8")
    if p.returncode:
        stop(p.stderr.strip().splitlines()[-1])
    print(f"""實測網頁已產生。開網頁（另一個 PowerShell，不要關）：
   cd {ROOT}
   node .venv\\nr\\node_modules\\node-red\\red.js --userDir {a.site} --settings {a.site}\\settings.js""")


def schedule(a):
    from contracts.v1.validate import SIM, Receiver
    from jsonschema import ValidationError
    if not a.host:
        stop("請用 --host 填主機代號")
    raw = Path(a.value).read_bytes().removeprefix(b"\xef\xbb\xbf")
    now = datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
    try:
        m = Receiver({**SIM, "data_source": "measured", "host_boot": a.host, "device_boot": "dev-" + "0" * 32}).accept(raw, TOPIC + "schedule", now, True)
    except ValidationError as e:
        stop(f"排程格式不符：{'/'.join(map(str, e.absolute_path)) or '整體結構'}，請 B 重做，不要自己改檔")
    except (ValueError, KeyError) as e:
        stop(f"排程不合規則（{e}），請 B 重做，不要自己改檔")
    h = m["threshold"]
    print(f"排程通過：版本 {m['schedule_version']}、有效至 {m['valid_until']}、設定 {m['config_version']}、門檻 "
          f"{h['valid_min']}/{h['on_below']}/{h['off_above']}/{h['valid_max']}（請和組長的四個數字核對）")
    if a.dry_run:
        return
    p = client("mosquitto_pub.exe", "127.0.0.1", a.port, "guava-scheduler", secret(a.secrets, "guava-scheduler"),
               "-q", "1", "-r", "-t", TOPIC + "schedule", "-m", raw.decode("utf8"))
    if p.returncode:
        stop("發布失敗，確認 Broker 視窗開著")
    got = client("mosquitto_sub.exe", "127.0.0.1", a.port, "esp01-dev", secret(a.secrets, "esp01-dev"),
                 "-t", TOPIC + "schedule", "-C", "1", "-W", "4", "-N").stdout
    if got.strip() != raw.decode("utf8").strip():
        stop("讀回內容不同，請重新發布")
    print("已發布，並用板子帳號讀回相同內容。")
    # 網頁帳號沒有讀排程的權限，日出日落與門檻改讀這份副本（只存已發布且讀回相同的內容）
    keep = Path(a.data) / "schedules" / f"v{m['schedule_version']}.json"
    keep.parent.mkdir(parents=True, exist_ok=True)
    keep.write_bytes(raw)
    print(f"已存給網頁用的副本：{keep}")


def data(a):
    db = Path(a.data) / "platform.sqlite"
    if not db.exists():
        stop("還沒有實測資料庫，網頁尚未啟動或沒收到資料")
    c = sqlite3.connect(f"{db.resolve().as_uri()}?mode=ro", uri=True)
    for k, n, last in c.execute("SELECT kind,count(*),max(occurred) FROM messages GROUP BY kind"):
        print(f"  {k:<10} {n} 筆，最新 {last}")
    for r, n in c.execute("SELECT reason,count(*) FROM rejects GROUP BY reason"):
        print(f"  拒收 {r}：{n} 筆")
    c.close()


def main():
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=("prep", "check", "boot", "schedule", "data"))
    ap.add_argument("value", nargs="?", help="boot 的 dev-…，或 schedule 的檔案")
    ap.add_argument("--ip"); ap.add_argument("--host", default="c-host-1222a", help="主機代號，韌體 host_boot 與排程 boot_id 要相同；預設 c-host-1222a")
    ap.add_argument("--rebuild", action="store_true", help="重新產生實測網頁（之後要重開網頁）")
    ap.add_argument("--dry-run", action="store_true", help="排程只核對、不發布")
    ap.add_argument("--port", type=int, default=1884, help=argparse.SUPPRESS)          # 以下供演練隔離
    ap.add_argument("--config", default=str(ROOT / "config"), help=argparse.SUPPRESS)
    ap.add_argument("--site", default=".venv\\nr-measured", help=argparse.SUPPRESS)
    ap.add_argument("--data", default="data/measured", help=argparse.SUPPRESS)
    ap.add_argument("--secrets", default=str(ROOT.parent / "guava-iot/private/C_密碼_1222.txt"), help=argparse.SUPPRESS)
    a = ap.parse_args()
    os.chdir(ROOT)
    if a.step in ("boot", "schedule") and not a.value:
        ap.error(f"{a.step} 缺少" + ("dev-…" if a.step == "boot" else "檔案"))
    globals()[a.step](a)


if __name__ == "__main__":
    main()
