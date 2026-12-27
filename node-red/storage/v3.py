"""v3 儀表板的資料查詢：唯讀開 SQLite，不寫入、不連網。由 Node-RED exec 執行，輸出一行 JSON。

- rows：過去 5 小時，每 2 分鐘一格（取該格最後一筆），沒收到就標 gap，不補數值。
- tonight：今晚日落到日出，燈旁光感確認亮／滅／未知／失聯的小時數；沒有當天日出日落就回 null，不猜。
- nights：最近 7 夜。亮燈時間從天暗後開燈算到關燈（前一天中午到隔天中午的確認亮），和固定 18:00～06:00 的 12 小時比。
- events：開關燈事件。原因只取第 1 版，歸成四個詞：日落、光照、備援、手動；故障與鎖定照原文，不硬套。
- schedule：已發布的排程（--schedules 資料夾，field.py schedule 發布成功後存的副本），沒有就用資料庫收到的。
- calibration：node-red/calibration_days.json，天暗比日落晚幾分鐘；三天都確認才算平均。

用法：v3.py --db X [--schedules 資料夾] [--now ISO 時間，測試用]
      v3.py --db X --q <base64 JSON {"since","until"}>   歷史頁明細，參數沿用 query.py 的驗證，最多 5000 筆
"""
import argparse, base64, json, sqlite3, sys
from datetime import datetime, time, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from energy import BASELINE_H, MAX_GAP_S, TPE, account, connect, load_samples
from query import LIMIT_MAX, parse_params, query

HERE = Path(__file__).resolve().parents[1]
TRIGGER = json.loads((HERE / "reasons.json").read_text(encoding="utf8"))["trigger"]
WORD = {"SUNSET_REACHED": "日落", "CUTOFF_REACHED": "日落", "DARK_CONFIRMED": "光照", "BRIGHT_CONFIRMED": "光照",
        "CWA_S0": "備援", "AMBIENT_FAULT": "備援", "AMBIENT_UNAVAILABLE": "備援", "MANUAL": "手動", "MANUAL_ENDED": "手動",
        # 保護動作不屬於四個詞，照實寫成鎖定，不硬套
        "SAFETY_LOCK": "鎖定", "GUARD_LOCK_RESTORED": "鎖定"}
SPAN_MIN, STEP_MIN, NIGHTS = 300, 2, 7
AXIS_START, AXIS_H = time(16, 0), 16          # 每夜時段圖：16:00 到隔天 08:00


def base_day(now):
    """今晚屬於哪一天：早上 8 點前仍算前一晚。"""
    return (now - timedelta(hours=8)).date()


def reason(code):
    if not code:
        return None
    return WORD.get(code) or TRIGGER.get(code, code)


def sql_time(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def bodies(db, kind, since=None, limit=None):
    sql, args = "SELECT body FROM messages WHERE kind=?", [kind]
    if since:
        sql += " AND julianday(occurred)>=julianday(?)"; args.append(sql_time(since))
    sql += " ORDER BY id DESC" + (f" LIMIT {int(limit)}" if limit else "")
    return [json.loads(b) for b, in db.execute(sql, args)]


def load_schedules(db, folder):
    """回傳 (目前排程, 各日日出日落)；同一天以較新的排程為準。"""
    found = []
    if folder and Path(folder).is_dir():
        for f in Path(folder).glob("*.json"):
            try:
                found.append(json.loads(f.read_text(encoding="utf-8-sig")))
            except (OSError, ValueError):
                continue
    found = [m for m in found if isinstance(m, dict) and m.get("kind") == "schedule"] or bodies(db, "schedule", limit=20)
    found.sort(key=lambda m: (m.get("schedule_version") or 0, m.get("updated_at") or ""))
    sun = {}
    for m in found:
        for d in m.get("days", []):
            if d.get("cwa_valid"):
                sun[d["date"]] = {"rise": d["cwa_sunrise"], "set": d["cwa_sunset"], "diff": d.get("set_diff_min")}
    return (found[-1] if found else None), sun


def when(sun, day, key):
    v = (sun.get(day.isoformat()) or {}).get(key)
    return datetime.fromisoformat(v) if v else None


def telemetry_rows(db, now):
    n, end = SPAN_MIN // STEP_MIN, now.replace(second=0, microsecond=0)
    end -= timedelta(minutes=end.minute % STEP_MIN) - timedelta(minutes=STEP_MIN)
    start, cells = end - timedelta(minutes=SPAN_MIN), {}
    for m in bodies(db, "telemetry", start):
        i = int((datetime.fromisoformat(m["timestamp"]) - start).total_seconds() // (STEP_MIN * 60)) if m.get("timestamp") else -1
        if 0 <= i < n and i not in cells:                 # 由新到舊，每格留最後一筆
            cells[i] = m
    out = []
    for i in range(n):
        m, t = cells.get(i), (start + timedelta(minutes=i * STEP_MIN)).isoformat()
        if not m:
            out.append({"t": t, "gap": True}); continue
        h = m.get("channel_health") or {}
        ok = lambda k, v: v if h.get(k) == "VALID" else None
        amb = m.get("ambient_health") == "VALID"
        out.append({"t": t, "gap": False, "raw": m.get("ambient_raw") if amb else None, "cv": m.get("config_version"),
                    "temp": ok("dht", m.get("temperature_c")), "hum": ok("dht", m.get("humidity_pct")),
                    "soil": ok("soil", m.get("soil_raw")), "lamp": ok("lamp", m.get("lamp_sensor_raw")),
                    "fb": m.get("lamp_feedback"), "st": m.get("control_strategy"),
                    "h": [amb, h.get("lamp") == "VALID", h.get("dht") == "VALID", h.get("soil") == "VALID"]})
    return out


def hours(a):
    return {k: round(a[k] / 3600, 3) for k in ("on", "off", "unknown", "lost")}


def segments(samples, ws, we, now, gap):
    """[起, 訖, 狀態] 以 ws 起算小時；L 亮、O 滅、U 未知、N 沒收到。相同狀態相連就合併。"""
    end, out = min(we, now), []
    if end <= ws:
        return out
    def put(a, b, k):
        a, b = max(a, ws), min(b, end)
        if b <= a:
            return
        x, y = (a - ws).total_seconds() / 3600, (b - ws).total_seconds() / 3600
        if out and out[-1][2] == k and x - out[-1][1] < 1e-3: out[-1][1] = round(y, 4)
        else: out.append([round(x, 4), round(y, 4), k])
    prior = [s for s in samples if s[0] < ws]
    pts, cur = prior[-1:] + [s for s in samples if ws <= s[0] < end], ws
    for i, (t, fb, _) in enumerate(pts):
        put(cur, t, "N")
        nxt = pts[i + 1][0] if i + 1 < len(pts) else end
        cur = min(nxt, t + gap)
        put(t, cur, {"ON": "L", "OFF": "O"}.get(fb, "U"))
    put(cur, end, "N")
    return out


def night(day, samples, sun, now, gap):
    noon = datetime.combine(day, time(12), TPE)
    a = account(samples, noon, noon + timedelta(days=1), now, gap)
    s = when(sun, day, "set") or datetime.combine(day, time(18), TPE)
    r = when(sun, day + timedelta(days=1), "rise") or datetime.combine(day + timedelta(days=1), time(6), TPE)
    dark = account(samples, s, r, now, gap)              # 只有天黑期間的缺漏會影響比較
    ax = datetime.combine(day, AXIS_START, TPE)
    miss = (dark["unknown"] + dark["lost"]) / 3600
    return {"d": day.isoformat(), "on": round(a["on"] / 3600, 3), "miss": round(miss, 3), "n": a["n"], "done": now >= r,
            "seg": segments(samples, ax, ax + timedelta(hours=AXIS_H), now, gap) if a["n"] else []}


def lamp_events(db, now):
    seen = {}
    for m in reversed(bodies(db, "event", now - timedelta(days=NIGHTS))):
        e = seen.setdefault((m["boot_id"], m["event_id"]), {"id": m["event_id"], "type": m["event_type"], "t": m.get("started_at") or m.get("timestamp"),
                                                            "why": None, "code": None, "rev": 0, "cmd": None})
        if m["revision"] == 1:
            e["code"], e["why"] = m.get("decision_reason"), reason(m.get("decision_reason"))
        if m["revision"] > e["rev"]:
            e.update(rev=m["revision"], phase=m["phase"], res=m.get("decision_reason"))
        e["cmd"] = e["cmd"] or m.get("command_id")
    return sorted(seen.values(), key=lambda e: e["t"] or "", reverse=True)[:60]


def calibration(path, sun, day):
    try:
        days = json.loads(Path(path).read_text(encoding="utf8"))["days"]
    except (OSError, ValueError, KeyError):
        days = []
    days = [{"date": d["date"], "min": d.get("late_min"), "ok": d.get("confirmed") is True} for d in days][:3]
    full = len(days) == 3 and all(d["min"] is not None and d["ok"] for d in days)
    avg = round(sum(d["min"] for d in days) / 3, 2) if full else None
    nxt = when(sun, day + timedelta(days=1), "set")
    # 網頁只取到分鐘，先加 30 秒，讓顯示變成四捨五入
    return {"days": days, "avg": avg, "next_dark": (nxt + timedelta(minutes=avg, seconds=30)).isoformat() if full and nxt else None}


def report(db, now, folder, calib):
    day, gap = base_day(now), timedelta(seconds=MAX_GAP_S)
    sched, sun = load_schedules(db, folder)
    first = day - timedelta(days=NIGHTS - 1)
    samples = load_samples(db, datetime.combine(first, time(12), TPE) - gap, now + timedelta(minutes=5))
    s, r = when(sun, day, "set"), when(sun, day + timedelta(days=1), "rise")
    return {"ok": True, "now": now.isoformat(), "day": day.isoformat(), "set": s and s.isoformat(), "rise": r and r.isoformat(),
            "rise_today": (sun.get(day.isoformat()) or {}).get("rise"), "diff": (sun.get(day.isoformat()) or {}).get("diff"),
            "schedule": sched and {k: sched.get(k) for k in ("schedule_version", "source", "updated_at", "valid_until", "config_version", "threshold")},
            "rows": telemetry_rows(db, now), "tonight": hours(account(samples, s, r, now, gap)) if s and r else None,
            "tonight_h": round((r - s).total_seconds() / 3600, 3) if s and r else None,
            "nights": [night(first + timedelta(days=i), samples, sun, now, gap) for i in range(NIGHTS)], "baseline_h": BASELINE_H,
            "events": lamp_events(db, now), "calibration": calibration(calib, sun, day)}


NAME = {"LAMP_ON": "開燈", "LAMP_OFF": "關燈", "LAMP_FAULT": "燈具異常", "AMBIENT_FAULT": "光敏讀不到", "TIME_FAULT": "時間異常",
        "OFFLINE": "連線中斷", "CWA_FAULT": "氣象署資料異常", "SCHEDULE_FAULT": "排程異常"}
PHASE = {"REQUESTED": "已要求", "CONFIRMED": "燈旁光感已確認", "DEGRADED": "異常中", "RECOVERED": "已恢復", "FAILED": "失敗"}


def records(db, q):
    """歷史頁明細：只回畫面要用的欄位。事件附四個詞的原因。"""
    p = json.loads(base64.b64decode(q, validate=True))
    p = parse_params({"kind": "all", "since": p.get("since"), "until": p.get("until"), "limit": LIMIT_MAX})
    if not p["since"] or not p["until"]:
        raise ValueError("range")
    rows, cut = query(db, p)
    first = {(b, e): w for b, e, w in db.execute(
        "SELECT boot,json_extract(body,'$.event_id'),json_extract(body,'$.decision_reason') FROM messages WHERE kind='event' AND json_extract(body,'$.revision')=1")}
    out = []
    for r in rows:
        if r["kind"] == "reject":
            continue
        x = {"k": r["kind"], "t": r["occurred"] or r["received"], "x": r["summary"]}
        m = json.loads(r["body"])
        if r["kind"] == "telemetry":
            h = m.get("channel_health") or {}
            dht = h.get("dht") == "VALID"
            x.update(raw=m.get("ambient_raw") if m.get("ambient_health") == "VALID" else None, cv=m.get("config_version"), fb=m.get("lamp_feedback"),
                     temp=m.get("temperature_c") if dht else None, hum=m.get("humidity_pct") if dht else None)
        elif r["kind"] == "event":
            why = reason(first.get((r["boot"], m.get("event_id"))))
            x["x"] = f"{NAME.get(m['event_type'], m['event_type'])}，{PHASE.get(m['phase'], m['phase'])}，原因：{why or '未知'}"
        out.append(x)
    return {"ok": True, "rows": out, "truncated": cut}


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8", newline="\n"); sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", required=True)
    ap.add_argument("--schedules")
    ap.add_argument("--calib", default=str(HERE / "calibration_days.json"))
    ap.add_argument("--now")
    ap.add_argument("--q")
    a = ap.parse_args(argv)
    now = datetime.fromisoformat(a.now) if a.now else datetime.now(TPE).replace(microsecond=0)
    try:
        db = connect(a.db)
        try:
            print(json.dumps(records(db, a.q) if a.q else report(db, now, a.schedules, a.calib), ensure_ascii=False))
        finally:
            db.close()
    except (ValueError, KeyError, FileNotFoundError, sqlite3.Error) as e:
        print(json.dumps({"ok": False, "reason": type(e).__name__}))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
