"""把 v3 儀表板掛進某個站台的 flows.json（網址 /v3）。原本的 /dashboard、build_ui.py 與 repo 的 flows.json 都不動。

- 讀：/v3/state 平台即時狀態、/v3/history 與 /v3/records 由 storage/v3.py 唯讀查資料庫。
- 寫：/v3/command 只把 ON／OFF／AUTO 交給原本的「建立命令」節點；那個節點沒開放燈控時，這裡也直接拒絕。
- 每次先備份成 flows.before-v3.json（只留第一次的），可重複執行。build_ui.py 或 field.py boot --rebuild 之後要再跑一次。
- --line-dir：放 D 的 line_test.cjs、policy.cjs、subflow.json 的資料夾。先離線試一筆實測事件，D 的規則不收就停下，不會假裝準備好。
  權杖與收件者只從 Node-RED 的環境變數讀，不寫入任何檔案；沒設定就不會發送。板子重開（boot 變了）要重跑這一步並重開網站。

用法（專案根目錄）：
  .venv\\Scripts\\python.exe node-red/ui/v3_site.py --site .venv\\nr-measured [--line-dir 資料夾]
"""
import argparse, json, re, shutil, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "node-red"))
TAB, STATE_ID, CMD_ID, DAEMON = "c400000000000000", "c200000000000020", "c200000000000040", "c100000000000004"
SUBFLOW, D_HTTP = "a124000000000003", "a1240000000000d5"
nid = lambda n: "c4%014d" % n

STORE = "// 平台狀態給 v3 讀；只留在記憶體\nglobal.set('v3p', msg.payload);\nreturn null;"
STATE = """const p = global.get('v3p') || {};
const pick = k => p[k] === undefined ? null : p[k];
msg.payload = { now: Date.now(), source: '__SOURCE__', locked: __LOCKED__, on_s: __ON__, off_s: __OFF__, line: '__LINE__',
    p: { telemetry: pick('telemetry'), status: pick('status'), received: pick('received'), schedule: pick('schedule'), ctl: pick('ctl'),
         cmds: pick('cmds'), nodes: pick('nodes'), rejects: pick('rejects'), notify: pick('notify'),
         events: (p.events || []).slice(0, 5).map(e => ({ event_id: e.event_id, revision: e.revision })) } };
msg.headers = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' };
return msg;"""
PARAM = """// 只收固定格式的時間，轉 base64 後交給 v3.py 再驗一次
const q = msg.req.query || {}, ok = v => typeof v === 'string' && /^\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}$/.test(v);
if (!ok(q.since) || !ok(q.until)) { msg.statusCode = 400; msg.payload = { ok: false, reason: 'range' }; return [null, msg]; }
msg.payload = '--q ' + Buffer.from(JSON.stringify({ since: q.since, until: q.until })).toString('base64');
return [msg, null];"""
RESULT = """let r; try { r = JSON.parse(msg.payload); } catch (e) { r = { ok: false, reason: 'no_output' }; }
msg.statusCode = r.ok ? 200 : 503; msg.payload = r;
msg.headers = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' };
return msg;"""
COMMAND = """// 只收同網站送來的 JSON；沒開放燈控就不送
const h = msg.req.headers || {}, op = (msg.payload || {}).op;
const no = (code, reason) => { msg.statusCode = code; msg.payload = { ok: false, reason }; return [null, msg]; };
let from = ''; try { from = new URL(h.origin).host; } catch (e) { return no(403, 'origin'); }
if (from !== h.host || !/^application\\/json/.test(h['content-type'] || '')) return no(403, 'origin');
if (!['ON', 'OFF', 'AUTO'].includes(op)) return no(400, 'op');
if (__LOCKED__) return no(403, 'locked');
const out = { payload: op }; msg.payload = { ok: true };
return [out, msg];"""

CHECK = """const {register}=require(process.argv[1]+'/policy.cjs'),m=JSON.parse(process.argv[2]),s={incidents:{},jobs:{},pushed:0};
const cfg={data_source:'measured',channel:'line-test',site_id:m.site_id,device_id:m.device_id,device_boot:m.boot_id};
const r=register(s,'guava/esp01/event',m,cfg,()=>'00000000-0000-4000-8000-000000000000',Date.parse(m.timestamp)+1000,false);
process.stdout.write(r&&r.job?'ok':'no:'+((r&&r.reason)||'NO_JOB'));"""


def line_nodes(folder, boot):
    """用 D 的 line_test.cjs 產生通知子流程；D 的檔案只複製到暫存夾執行，不修改。"""
    from merge import d_build
    folder = Path(folder)
    if miss := [n for n in ("line_test.cjs", "policy.cjs", "subflow.json") if not (folder / n).exists()]:
        raise SystemExit("停止：LINE 資料夾少了 " + "、".join(miss) + "，請跟 D 要")
    with tempfile.TemporaryDirectory() as d:
        n = Path(d) / "node-red/notify"; n.mkdir(parents=True); (Path(d) / "config").mkdir()
        for f in folder.iterdir():
            if f.suffix in (".cjs", ".json"): shutil.copy(f, n)
        shutil.copy(ROOT / "config/simulation.json", Path(d) / "config")
        ev = json.loads((ROOT / "contracts/v1/examples/measured/event.json").read_text(encoding="utf8"))
        ev.update(boot_id=boot, revision=1, event_type="AMBIENT_FAULT", phase="DEGRADED", severity="WARNING", decision_reason="AMBIENT_UNAVAILABLE", recovered_at=None)
        p = subprocess.run(["node", "-e", CHECK, n.as_posix(), json.dumps(ev)], capture_output=True, text=True, encoding="utf8")
        if p.stdout != "ok":
            raise SystemExit(f"停止：D 的 policy.cjs 不收實測事件（{p.stdout or p.stderr.strip().splitlines()[-1]}），接上去也一則都不會發。請跟 D 要支援實測的新版")
        return d_build(n / "line_test.cjs", boot)


def nodes(html, site_flows, schedules, line):
    cmd = next(n for n in site_flows if n["id"] == CMD_ID)["func"]
    args = next(n for n in site_flows if n["id"] == DAEMON)["args"]
    db = re.search(r"--db (\S+)", args)
    source = "measured" if "--source measured" in args else "simulation"
    locked = "if (false) return null;" not in cmd
    lease = re.search(r"\(op === 'ON' \? (\d+) : (\d+)\) \* 1000", cmd)
    if not db or not lease:
        raise SystemExit("停止：這個站台的流程不是 build_ui.py 產生的，先照 STARTUP 建站")
    if source == "measured" and lease.groups() != ("300", "600"):
        raise SystemExit(f"停止：手動時間是開燈 {lease[1]} 秒、關燈 {lease[2]} 秒，組長指定 300 與 600，請用 --manual-on-seconds 300 重建")
    fill = lambda s: (s.replace("__SOURCE__", source).replace("__LOCKED__", "true" if locked else "false")
                      .replace("__ON__", lease[1]).replace("__OFF__", lease[2]).replace("__LINE__", line))
    py = f".venv\\Scripts\\python.exe node-red/storage/v3.py --db {db[1]}" + (f" --schedules {schedules}" if source == "measured" else "")
    N = lambda n, typ, name, x, y, wires, **k: {"id": nid(n), "type": typ, "z": TAB, "name": name, "x": x, "y": y, "wires": wires, **k}
    F = lambda n, name, code, x, y, wires: N(n, "function", name, x, y, wires, func=fill(code), outputs=len(wires), timeout=0, noerr=0, initialize="", finalize="", libs=[])
    I = lambda n, method, url, y, w: N(n, "http in", "", 130, y, [[nid(w)]], url=url, method=method, upload=False, swaggerDoc="")
    E = lambda n, name, x, y, w, add: N(n, "exec", name, x, y, [[nid(w)], [], []], command=py, addpay=add, append="", useSpawn="false", timer="20", winHide=True, oldrc=False)
    out = lambda n, y: N(n, "http response", "", 900, y, [], statusCode="", headers={})
    return [{"id": TAB, "type": "tab", "label": "C v3 儀表板", "disabled": False, "info": "由 ui/v3_site.py 產生。只讀資料；燈控仍走原本的建立命令節點。"},
            F(1, "存平台狀態", STORE, 150, 40, [[]]),
            I(2, "get", "/v3", 100, 3),
            N(3, "template", "v3 頁面", 340, 100, [[nid(4)]], field="payload", fieldType="msg", format="html", syntax="plain", template=html, output="str"),
            F(4, "標頭", "msg.headers = { 'Content-Type': 'text/html; charset=utf-8', 'Cache-Control': 'no-store', 'X-Frame-Options': 'SAMEORIGIN' };\nreturn msg;", 560, 100, [[nid(5)]]), out(5, 100),
            I(6, "get", "/v3/state", 160, 7), F(7, "即時狀態", STATE, 340, 160, [[nid(8)]]), out(8, 160),
            I(9, "get", "/v3/history", 220, 10), E(10, "v3.py（唯讀）", 340, 220, 11, ""), F(11, "結果", RESULT, 560, 220, [[nid(12)]]), out(12, 220),
            I(13, "get", "/v3/records", 280, 14), F(14, "時間格式", PARAM, 340, 280, [[nid(15)], [nid(17)]]), E(15, "v3.py 明細（唯讀）", 540, 280, 16, "payload"),
            F(16, "結果", RESULT, 740, 280, [[nid(17)]]), out(17, 280),
            I(18, "post", "/v3/command", 340, 19), F(19, "燈控把關", COMMAND, 340, 340, [[CMD_ID], [nid(20)]]), out(20, 340)], locked, source


def main():
    sys.stdout.reconfigure(encoding="utf-8"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--site", required=True); ap.add_argument("--line-dir")
    ap.add_argument("--schedules", default="data/measured/schedules"); ap.add_argument("--boot-file", default="data/measured/boot.json")
    a = ap.parse_args()
    path = Path(a.site) / "flows.json"
    if not path.exists():
        raise SystemExit(f"停止：沒有 {path}")
    flows = [n for n in json.loads(path.read_text(encoding="utf8")) if not n["id"].startswith("c4") or n.get("z", TAB) != TAB]
    line = "test" if any(n["id"] == D_HTTP for n in flows) else "mock"
    if a.line_dir:
        new = line_nodes(a.line_dir, json.loads(Path(a.boot_file).read_text(encoding="utf8"))["device_boot"])
        flows, line = new + [n for n in flows if n["id"] != SUBFLOW and n.get("z") != SUBFLOW], "test"
    add, locked, source = nodes((Path(__file__).with_name("v3.html")).read_text(encoding="utf8"), flows, a.schedules, line)
    st = next(n for n in flows if n["id"] == STATE_ID)
    st["wires"][0] = [w for w in st["wires"][0] if w != nid(1)] + [nid(1)]
    flows += add
    ids = [n["id"] for n in flows]
    if len(ids) != len(set(ids)):
        raise SystemExit("停止：節點 ID 重複")
    if not (b := path.with_name("flows.before-v3.json")).exists():
        shutil.copy(path, b)
    path.write_text(json.dumps(flows, ensure_ascii=False, indent=2), encoding="utf8")
    print(f"v3 已掛上 {path}：{'實測' if source == 'measured' else '模擬'}、燈控{'未開放' if locked else '已開放'}、LINE {'測試帳號版' if line == 'test' else '只模擬'}。網址在原本的 port 後面加 /v3")


if __name__ == "__main__":
    main()
