"""C 平台歷史查詢與 CSV 匯出：唯讀開啟 SQLite，不寫入、不連網。

兩種用法：
- Node-RED（exec 節點，spawn 不經 shell）：query.py --db X --q <base64 JSON>
  JSON：{"kind": "all|telemetry|status|event|command|ack|schedule|reject",
         "since": "YYYY-MM-DDTHH:MM", "until": "YYYY-MM-DDTHH:MM", "limit": 1-5000}
  時間以台灣時間（+08:00）解讀；輸出一行 JSON {"ok", "rows", "count", "truncated"}。
- 命令列交 B 的 CSV：query.py --db X --csv out.csv [--kind ...] [--since ...] [--until ...]
  欄位與 demo.py 的 messages.csv 相同（device,boot,kind,seq,occurred,received,body），body 為完整原文。

所有參數先驗證：種類只接受白名單，時間只接受固定格式，筆數有上限。資料庫以 mode=ro 開啟。
"""
import argparse, base64, csv, json, re, sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DEFAULT_DB = Path("data/simulated/output/platform.sqlite")
TPE = timezone(timedelta(hours=8))
KINDS = ("telemetry", "status", "event", "command", "ack", "schedule")
LIMIT_DEFAULT, LIMIT_MAX = 500, 5000
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$")
CSV_COLS = ("device", "boot", "kind", "seq", "occurred", "received", "body")

ONOFF = {"ON": "亮", "OFF": "滅", "UNKNOWN": "未知", "PENDING": "待確認"}
STRATEGY = {"NORMAL": "自動", "MANUAL": "手動", "HOLD": "保持", "S0": "保守", "BLOCKED": "封鎖"}
OPERATION = {"ON": "手動開燈", "OFF": "手動關燈", "AUTO": "返回自動"}
RESULT = {"ACCEPTED": "已受理", "APPLIED": "已執行", "REJECTED": "已拒絕"}


def parse_params(p):
    """驗證查詢參數，不合法直接丟 ValueError（訊息為代碼，供畫面顯示）。"""
    if not isinstance(p, dict):
        raise ValueError("params")
    kind = p.get("kind") or "all"
    if kind not in ("all", "reject") + KINDS:
        raise ValueError("kind")
    out = {"kind": kind}
    for key in ("since", "until"):
        v = p.get(key) or None
        if v is not None:
            if not isinstance(v, str) or not TIME_RE.match(v):
                raise ValueError(key)
            v = datetime.fromisoformat(v).replace(tzinfo=TPE)
        out[key] = v
    if out["since"] and out["until"] and out["since"] > out["until"]:
        raise ValueError("range")
    limit = p.get("limit", LIMIT_DEFAULT)
    if not isinstance(limit, int) or isinstance(limit, bool) or not 1 <= limit <= LIMIT_MAX:
        raise ValueError("limit")
    out["limit"] = limit
    return out


def utc_text(dt):
    """轉成 SQLite julianday 可直接比較的 UTC 文字。"""
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def local_iso(utc):
    """rejects/received 欄位是 SQLite CURRENT_TIMESTAMP（UTC），轉台灣時間顯示。"""
    if not utc:
        return None
    return datetime.fromisoformat(utc).replace(tzinfo=timezone.utc).astimezone(TPE).isoformat()


_R = json.loads((Path(__file__).resolve().parents[1] / "reasons.json").read_text(encoding="utf8"))
ACK_REASON, TRIGGER = _R["ack"], _R["trigger"]


def triggers(db):
    """事件觸發原因只在第 1 版；後續版本的 decision_reason 會變成光學結果。"""
    return {(b, e): TRIGGER.get(w, w) for b, e, w in db.execute(
        "SELECT boot,json_extract(body,'$.event_id'),json_extract(body,'$.decision_reason') FROM messages "
        "WHERE kind='event' AND json_extract(body,'$.revision')=1")}


def summary(kind, m, trigger=None):
    """一行中文摘要；欄位缺漏時顯示未知，不補造數值。"""
    g = lambda k: m.get(k)
    if kind == "telemetry":
        return (f"環境光 {g('ambient_raw') if g('ambient_raw') is not None else '未知'} ADC・"
                f"{STRATEGY.get(g('control_strategy'), g('control_strategy') or '未知')}・"
                f"燈旁回饋 {ONOFF.get(g('lamp_feedback'), '未知')}")
    if kind == "status":
        return f"{'上線' if g('online') else '離線'}・時間來源 {g('time_source') or '未知'}・排程版本 {g('schedule_version')}"
    if kind == "event":
        return f"{g('event_type')}・{g('phase')}・{g('severity')}・觸發 {trigger or '未知'}（{g('event_id')} 第 {g('revision')} 版）"
    if kind == "command":
        return f"{OPERATION.get(g('operation'), g('operation'))}（{g('command_id')}）"
    if kind == "ack":
        return f"{RESULT.get(g('result'), g('result'))} {ACK_REASON.get(g('reason'), g('reason'))}（{g('command_id')}）・燈旁回饋 {ONOFF.get(g('lamp_feedback'), '未知')}"
    if kind == "schedule":
        return f"排程版本 {g('schedule_version')}・來源 {g('source')}・有效至 {g('valid_until')}"
    return ""


def connect(path):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError("db")
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def query(db, params):
    """回傳 (rows, truncated)，最新在前。多取一筆判斷是否被截斷。"""
    p = params
    take = p["limit"] + 1
    rows = []
    if p["kind"] != "reject":
        where, args = [], []
        if p["kind"] != "all":
            where.append("kind=?"); args.append(p["kind"])
        if p["since"]:
            where.append("julianday(occurred)>=julianday(?)"); args.append(utc_text(p["since"]))
        if p["until"]:
            where.append("julianday(occurred)<julianday(?)"); args.append(utc_text(p["until"] + timedelta(minutes=1)))
        sql = ("SELECT id,device,boot,kind,seq,occurred,received,body FROM messages"
               + (" WHERE " + " AND ".join(where) if where else "")
               + " ORDER BY julianday(occurred) DESC, id DESC LIMIT ?")
        first = triggers(db) if p["kind"] in ("all", "event") else {}
        for rid, dev, boot, kind, seq, occ, rec, body in db.execute(sql, args + [take]):
            try:
                m = json.loads(body)
            except ValueError:
                m = {}
            rows.append({"id": rid, "kind": kind, "device": dev, "boot": boot, "seq": seq,
                         "occurred": occ, "received": local_iso(rec), "summary": summary(kind, m, first.get((boot, m.get("event_id")))), "body": body})
    if p["kind"] in ("all", "reject"):
        where, args = [], []
        if p["since"]:
            where.append("julianday(received)>=julianday(?)"); args.append(utc_text(p["since"]))
        if p["until"]:
            where.append("julianday(received)<julianday(?)"); args.append(utc_text(p["until"] + timedelta(minutes=1)))
        sql = ("SELECT id,received,topic,size,reason FROM rejects"
               + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?")
        for rid, rec, topic, size, reason in db.execute(sql, args + [take]):
            rows.append({"id": rid, "kind": "reject", "device": None, "boot": None, "seq": None,
                         "occurred": local_iso(rec), "received": local_iso(rec),
                         "summary": f"{reason}（{topic}，{size} bytes）", "body": None})
        rows.sort(key=lambda r: datetime.fromisoformat(r["occurred"]) if r["occurred"] else datetime.min.replace(tzinfo=TPE),
                  reverse=True)
    truncated = len(rows) > p["limit"]
    return rows[:p["limit"]], truncated


def export_csv(db, params, out):
    """匯出 messages（不含拒收）；欄位同 demo.py，body 為完整原文。回傳筆數。"""
    if params["kind"] == "reject":
        raise ValueError("kind")
    params = dict(params, limit=LIMIT_MAX)
    rows, truncated = query(db, params)
    if truncated:
        raise ValueError("too_many")
    rows.reverse()  # 檔案內由舊到新
    with Path(out).open("w", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLS)
        for r in rows:
            if r["kind"] != "reject":
                w.writerow([r["device"], r["boot"], r["kind"], r["seq"], r["occurred"], r["received"], r["body"]])
    return sum(1 for r in rows if r["kind"] != "reject")


def main(argv=None):
    if hasattr(sys.stderr, "reconfigure"):  # cp950 環境下 argparse 中文錯誤也用 UTF-8
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--q", help="base64 JSON 查詢參數（Node-RED 用）")
    ap.add_argument("--csv", help="匯出 CSV 路徑")
    ap.add_argument("--kind", default="all")
    ap.add_argument("--since")
    ap.add_argument("--until")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):  # Windows 預設 cp950；固定 UTF-8 給 Node-RED
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    try:
        if args.q is not None:
            try:
                params = parse_params(json.loads(base64.b64decode(args.q, validate=True)))
            except (ValueError, TypeError) as e:
                code = str(e) if str(e).isidentifier() else "params"
                raise ValueError(code)
            db = connect(args.db)
            try:
                rows, truncated = query(db, params)
            finally:
                db.close()
            print(json.dumps({"ok": True, "rows": rows, "count": len(rows), "truncated": truncated,
                              "limit": params["limit"]}, ensure_ascii=False))
        elif args.csv:
            params = parse_params({"kind": args.kind, "since": args.since, "until": args.until})
            db = connect(args.db)
            try:
                n = export_csv(db, params, args.csv)
            finally:
                db.close()
            print(json.dumps({"ok": True, "csv": args.csv, "count": n}, ensure_ascii=False))
        else:
            ap.error("需要 --q 或 --csv")
    except (ValueError, FileNotFoundError, sqlite3.Error) as e:
        code = str(e) if str(e).isidentifier() else type(e).__name__
        print(json.dumps({"ok": False, "reason": code}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
