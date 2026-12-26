"""C 平台 T14 開燈時數與節能估算：唯讀開 SQLite，不寫入、不連網。

依 docs/architecture.md「歷史曲線與節能」：
- 每夜比較期間固定 18:00 至次日 06:00（台灣時間），基準 12 h。
- 開燈時數只計「燈旁回饋確認 ON」的區間；命令要求 ON 另欄（命令推估），不混算。
- 樣本間隔超過 max_gap 的部分算「失聯」，回饋 UNKNOWN／PENDING／缺值算「未知」，兩者都不當關燈。
- 節省 kWh = 綠光功率 W × (12 − 實際確認小時) / 1000，可為負。
  有失聯或未知時不給單一值，改列範圍（未知全亮～未知全滅）；當夜未結束或沒有資料則不比較。
- 功率只讀環境變數 LAMP_POWER_W（config/platform.env，依 A 的綠光配置）；沒有就只給時數，
  畫面另可輸入假設功率並明確標示「假設情境」。
- 今日時段按本地午夜切分，另給每日累計。

用法：
- Node-RED（exec）：energy.py --db X --q <base64 JSON {"end": "YYYY-MM-DD", "days": 1-14}>
- 命令列核對：energy.py --db X --end 2026-12-19 --days 7 [--csv nights.csv]
max_gap 預設 60 秒，與畫面「超過 60 秒可能失聯」一致；D 的 policy max_gap_s 核定後應改用該值。
"""
import argparse, base64, csv, json, os, re, sqlite3, sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

DEFAULT_DB = Path("data/simulated/output/platform.sqlite")
TPE = timezone(timedelta(hours=8))
BASELINE_H = 12
NIGHT_START, NIGHT_END = time(18, 0), time(6, 0)
MAX_GAP_S = 60
DAYS_MAX = 14
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NIGHT_COLS = ("night", "window_start", "window_end", "confirmed_on_h", "confirmed_off_h", "unknown_h", "lost_h",
              "command_on_h", "samples", "complete", "comparable", "reason", "power_w", "saving_kwh",
              "saving_min_kwh", "saving_max_kwh")


def power_from_env():
    """LAMP_POWER_W 必須是正數才採用；空白或格式錯都視為未提供。"""
    v = os.environ.get("LAMP_POWER_W", "").strip()
    try:
        w = float(v)
    except ValueError:
        return None
    return w if 0 < w < 10000 else None


def account(samples, ws, we, now, max_gap):
    """把 [ws, min(we, now)) 依樣本切段計時（秒）。

    samples：(t, feedback, command) 依時間排序，可含 ws 之前的樣本（只取最近一筆、且在 max_gap 內才延續狀態）。
    每個樣本的狀態最多延續 max_gap 秒，之後到下一筆之間算失聯。
    """
    end = min(we, now)
    out = {"on": 0.0, "off": 0.0, "unknown": 0.0, "lost": 0.0, "cmd_on": 0.0, "n": 0}
    if end <= ws:
        return out
    prior = [s for s in samples if s[0] < ws]
    pts = ([prior[-1]] if prior and ws - prior[-1][0] <= max_gap else []) + [s for s in samples if ws <= s[0] < end]
    out["n"] = sum(1 for s in pts if s[0] >= ws)
    if not pts:
        out["lost"] = (end - ws).total_seconds()
        return out
    if pts[0][0] > ws:
        out["lost"] += (pts[0][0] - ws).total_seconds()
    for i, (t, fb, cmd) in enumerate(pts):
        start = max(t, ws)
        nxt = pts[i + 1][0] if i + 1 < len(pts) else end
        covered = min(nxt, t + max_gap, end)
        dur = max(0.0, (covered - start).total_seconds())
        out[{"ON": "on", "OFF": "off"}.get(fb, "unknown")] += dur
        if cmd == "ON":
            out["cmd_on"] += dur
        out["lost"] += max(0.0, (nxt - max(covered, start)).total_seconds())
    return out


def hours(sec):
    return round(sec / 3600, 3)


def night_result(day, samples, now, max_gap, power_w):
    ws = datetime.combine(day, NIGHT_START, TPE)
    we = datetime.combine(day + timedelta(days=1), NIGHT_END, TPE)
    a = account(samples, ws, we, now, max_gap)
    r = {"night": day.isoformat(), "window_start": ws.isoformat(), "window_end": we.isoformat(),
         "confirmed_on_h": hours(a["on"]), "confirmed_off_h": hours(a["off"]), "unknown_h": hours(a["unknown"]),
         "lost_h": hours(a["lost"]), "command_on_h": hours(a["cmd_on"]), "samples": a["n"],
         "complete": now >= we, "comparable": False, "reason": None, "power_w": power_w,
         "saving_kwh": None, "saving_min_kwh": None, "saving_max_kwh": None}
    gap_h = (a["unknown"] + a["lost"]) / 3600
    on_h = a["on"] / 3600
    if now < ws:
        r["reason"] = "not_started"
    elif not r["complete"]:
        r["reason"] = "in_progress"
    elif a["n"] == 0:
        r["reason"] = "no_data"
    elif gap_h > 0:
        r["reason"] = "gaps"
    else:
        r["comparable"] = True
    if power_w and r["complete"] and a["n"]:
        if r["comparable"]:
            r["saving_kwh"] = round(power_w * (BASELINE_H - on_h) / 1000, 4)
        else:  # 未知全亮 → 最少節省；未知全滅 → 最多節省
            r["saving_min_kwh"] = round(power_w * (BASELINE_H - on_h - gap_h) / 1000, 4)
            r["saving_max_kwh"] = round(power_w * (BASELINE_H - on_h) / 1000, 4)
    return r


def day_result(day, samples, now, max_gap):
    ds = datetime.combine(day, time(0, 0), TPE)
    a = account(samples, ds, ds + timedelta(days=1), now, max_gap)
    return {"day": day.isoformat(), "confirmed_on_h": hours(a["on"]), "unknown_h": hours(a["unknown"]),
            "lost_h": hours(a["lost"]), "command_on_h": hours(a["cmd_on"]), "samples": a["n"],
            "complete": now >= ds + timedelta(days=1)}


def load_samples(db, since, until):
    """讀遙測的時間、燈旁回饋、命令；多讀 since 前 max_gap 的資料以延續狀態。"""
    sql = ("SELECT occurred, json_extract(body,'$.lamp_feedback'), json_extract(body,'$.lamp_command') FROM messages "
           "WHERE kind='telemetry' AND julianday(occurred)>=julianday(?) AND julianday(occurred)<julianday(?)")
    rows = []
    for occ, fb, cmd in db.execute(sql, (since.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                                         until.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))):
        try:
            t = datetime.fromisoformat(occ)
        except (TypeError, ValueError):
            continue  # 沒有可信時間的樣本不計入，避免補造
        if t.tzinfo is None:
            continue
        rows.append((t, fb, cmd))
    rows.sort(key=lambda r: r[0])
    return rows


def estimate(db, end, days, now, max_gap=MAX_GAP_S, power_w=None):
    first = end - timedelta(days=days - 1)
    since = datetime.combine(first, time(0, 0), TPE) - timedelta(seconds=max_gap)
    until = datetime.combine(end + timedelta(days=1), NIGHT_END, TPE)
    samples = load_samples(db, since, until)
    gap = timedelta(seconds=max_gap)
    ds = [first + timedelta(days=i) for i in range(days)]
    return {"ok": True, "baseline_h": BASELINE_H, "max_gap_s": max_gap, "power_w": power_w,
            "power_source": "LAMP_POWER_W" if power_w else None, "now": now.isoformat(),
            "nights": [night_result(d, samples, now, gap, power_w) for d in reversed(ds)],
            "days": [day_result(d, samples, now, gap) for d in reversed(ds)]}


def parse_params(p):
    if not isinstance(p, dict):
        raise ValueError("params")
    end = p.get("end")
    if not isinstance(end, str) or not DATE_RE.match(end):
        raise ValueError("end")
    end = date.fromisoformat(end)
    days = p.get("days", 7)
    if not isinstance(days, int) or isinstance(days, bool) or not 1 <= days <= DAYS_MAX:
        raise ValueError("days")
    return end, days


def connect(path):
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError("db")
    return sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)


def main(argv=None, now=None):
    if hasattr(sys.stderr, "reconfigure"):  # cp950 環境下 argparse 中文錯誤也用 UTF-8
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--q", help="base64 JSON 參數（Node-RED 用）")
    ap.add_argument("--end", help="最後一夜的開始日期 YYYY-MM-DD")
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--max-gap-s", type=int, default=MAX_GAP_S)
    ap.add_argument("--csv", help="把每夜結果寫成 CSV 供核對")
    args = ap.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    now = now or datetime.now(TPE).replace(microsecond=0)
    try:
        if args.q is not None:
            try:
                p = json.loads(base64.b64decode(args.q, validate=True))
            except (ValueError, TypeError):
                raise ValueError("params")
            end, days = parse_params(p)
        else:
            end, days = parse_params({"end": args.end or now.date().isoformat(), "days": args.days})
        if not 10 <= args.max_gap_s <= 3600:
            raise ValueError("max_gap")
        db = connect(args.db)
        try:
            r = estimate(db, end, days, now, args.max_gap_s, power_from_env())
        finally:
            db.close()
        if args.csv:
            with Path(args.csv).open("w", encoding="utf8", newline="") as f:
                w = csv.DictWriter(f, NIGHT_COLS)
                w.writeheader()
                w.writerows(reversed(r["nights"]))
        print(json.dumps(r, ensure_ascii=False))
    except (ValueError, FileNotFoundError, sqlite3.Error) as e:
        code = str(e) if str(e).isidentifier() else type(e).__name__
        print(json.dumps({"ok": False, "reason": code}, ensure_ascii=False))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
