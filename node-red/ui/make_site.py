"""從流程檔做一個獨立的 Node-RED 站台（聯測、實測或測試站），不改 repo 的 flows.json，也不碰 start.ps1 的模擬展示。

差異只在：站台資料夾、網頁 port、Broker port 與 clientid、Dashboard 標題。網頁一律只聽 127.0.0.1；
Node-RED 連 Broker 也走 127.0.0.1。實測 Broker（make_broker.py）不收匿名：加 --broker-user guava-platform，
密碼從環境變數 GUAVA_BROKER_PASSWORD 讀，沒有就提示輸入；只寫進站台資料夾的 flows_cred.json（.venv 與 *cred*.json 皆 git 忽略），不寫進流程。
做好後再用 build_ui.py 對站台的 flows.json 設定資料庫、來源、可信 boot。

用法（專案根目錄）：
  .venv\\Scripts\\python.exe node-red/ui/make_site.py --name joint --ui-port 1881 --broker-port 1884 [--src 流程檔]
  node .venv\\nr\\node_modules\\node-red\\red.js --userDir .venv\\nr-joint --settings .venv\\nr-joint\\settings.js
"""
import argparse, getpass, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESERVED_UI, RESERVED_BROKER = 1880, 1883  # start.ps1 模擬展示（備案）專用

sys.stdout.reconfigure(encoding="utf-8")  # cp950 環境下中文輸出與錯誤訊息都用 UTF-8
sys.stderr.reconfigure(encoding="utf-8")
ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
ap.add_argument("--name", required=True, help="站台名稱，英數字；資料夾為 .venv/nr-<name>")
ap.add_argument("--ui-port", type=int, required=True)
ap.add_argument("--broker-port", type=int, required=True)
ap.add_argument("--src", default=str(ROOT / "node-red/flows.json"), help="來源流程，預設 node-red/flows.json")
ap.add_argument("--title", help="Dashboard 標題後綴，預設用 --name")
ap.add_argument("--broker-user", help="Broker 帳號（實測站用平台帳號 guava-platform）；省略則匿名連線")
args = ap.parse_args()
if not args.name.isalnum() or args.name.lower() == "run":
    ap.error("--name 只能英數字，且不能用 run（start.ps1 的資料夾）")
if args.ui_port == RESERVED_UI or args.broker_port == RESERVED_BROKER:
    ap.error(f"{RESERVED_UI}/{RESERVED_BROKER} 保留給 start.ps1 模擬展示，請用其他 port")

site = ROOT / ".venv" / ("nr-" + args.name)
site.mkdir(parents=True, exist_ok=True)
flows = json.loads(Path(args.src).read_text(encoding="utf8"))
brokers, cred = 0, {}
for n in flows:
    if n["type"] == "mqtt-broker":
        brokers += 1
        if args.broker_user:
            pw = os.environ.get("GUAVA_BROKER_PASSWORD") or getpass.getpass(f"{args.broker_user} 的 Broker 密碼：")
            if not pw:
                ap.error("Broker 密碼不可空白")
            cred[n["id"]] = {"user": args.broker_user, "password": pw}
        n.update(broker="127.0.0.1", port=str(args.broker_port), clientid="guava-" + args.name,
                 name=f"本機 Broker（{args.title or args.name}，{args.broker_port}）")
        n.pop("credentials", None)
    elif n["type"] == "ui-base":
        n["name"] = f"芭樂園平台（{args.title or args.name}）"
assert brokers == 1, f"預期 1 個 Broker 設定，實際 {brokers}"
(site / "flows.json").write_text(json.dumps(flows, ensure_ascii=False, indent=2), encoding="utf8")
cred_file = site / "flows_cred.json"
if cred:
    cred_file.write_text(json.dumps(cred), encoding="utf8")   # credentialSecret false：純文字，只存本機
elif cred_file.exists():
    cred_file.unlink()                                         # 改回匿名時不留下舊帳密
(site / "settings.js").write_text(f"""module.exports = {{
  uiHost: "127.0.0.1",
  uiPort: {args.ui_port},
  flowFile: "flows.json",
  credentialSecret: false,
  externalModules: {{ autoInstall: false, palette: {{ allowInstall: false }} }},
  functionExternalModules: false
}};
""", encoding="utf8")
print(f"site {site.relative_to(ROOT)} ui 127.0.0.1:{args.ui_port} broker 127.0.0.1:{args.broker_port} "
      f"user {args.broker_user or '匿名'} nodes {len(flows)}")
