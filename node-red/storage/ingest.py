"""C 平台 MQTT 入庫程序：由 Node-RED daemon 節點常駐啟動，經標準輸入輸出逐行交換 JSON。

輸入一行：
- MQTT 訊息：{"topic": str, "b64": 原始 bytes 的 base64, "retained": true|false|缺省}
- 通知結果：{"notify": D 子流程輸出的 payload}（只由 Node-RED 內部節點送入）
輸出一行：{"ok": true, "stored": bool, "retained": true|false|null, "kind", ...}
         或 {"ok": false, "reason": str, ...}；可信 boot 載入或換代時輸出 {"ok": true, "control": "boot", ...}

- 驗證交給 contracts.v1.validate.Receiver（D 的契約），本檔不改契約，只在入庫前補 C 的隔離條件。
- 實收 retain 旗標只接受布林；缺省或型別錯誤記為 null（未知），不當成 false。
  event 與 command 僅接受明確 false；status 可保留，入庫時標記，供平台區分歷史快照與新鮮狀態。
- Receiver 先在副本上驗證，資料庫提交成功才換上副本；衝突、拒收、超界都不會推進修訂或命令序號。
- 裝置與主機 boot 只從可信設定檔（--boot-file）讀取，檔案變動即換代並重建 Receiver，不從來訊認領。
- --source measured 給實測：必須搭配 --boot-file，資料庫不可放在 data/simulated 底下（反之亦然）。
  契約 Receiver 尚未定義 measured 的 topic 時，啟動即回報 source_unsupported 並拒收全部訊息，
  不自行補 topic、不放寬來源驗證。無網路連線。
"""
import argparse, base64, copy, json, sqlite3, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
# daemon 節點無法設定 PYTHONPATH，自行加入專案根目錄以載入 contracts
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from jsonschema import ValidationError
from contracts.v1.validate import SIM, Receiver, time

SCHEMA = Path(__file__).with_name("schema.sql")
DEFAULT_DB = Path("data/simulated/output/platform.sqlite")
TPE = timezone(timedelta(hours=8))
RAW_KEEP = 8192  # 拒收原文最多保留的 bytes，避免異常大包塞爆資料庫
INT64_MAX = 2 ** 63 - 1
LIVE_ONLY = ("event", "command")  # 這兩種只接受明確 retain=false
# 舊資料庫補欄位（CREATE TABLE IF NOT EXISTS 不會改既有表）
COLUMNS = {
    "messages": [("retained", "INTEGER")],
    "notifications": [("outcome", "TEXT"), ("level", "TEXT"), ("mqtt_phase", "TEXT"), ("revision", "INTEGER"),
                      ("event_type", "TEXT"), ("command_id", "TEXT"), ("created_ms", "INTEGER"),
                      ("attempts", "TEXT"), ("text", "TEXT"), ("updated", "TEXT")],
}


def connect(path, source="simulation"):
    """開資料庫並建表。messages 的 CHECK 鎖定單一來源：模擬庫只收 simulation、實測庫只收 measured；
    既有資料庫的來源與要求不符時拋 ValueError("db_source")，不混存。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = "json_extract(body,'$.data_source') IS '%s'"
    text = SCHEMA.read_text("utf8")
    assert text.count(lock % "simulation") == 1
    db = sqlite3.connect(path)
    db.executescript(text.replace(lock % "simulation", lock % source))
    sql = db.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='messages'").fetchone()[0]
    if (lock % source) not in sql:
        db.close()
        raise ValueError("db_source")
    for table, cols in COLUMNS.items():
        have = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
        for name, typ in cols:
            if name not in have:
                db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {typ}")
    db.commit()
    return db


class BootSource:
    """可信 boot 設定檔：{"device_boot": str, "host_boot": str}。修改時間變動即重新載入。"""

    def __init__(self, path, base=SIM):
        self.path, self.stamp, self.current, self.base = Path(path), None, None, base

    def receiver(self):
        """回傳 (Receiver, 是否剛換代)。檔案內容不合法時拋 ValueError。"""
        stamp = self.path.stat().st_mtime_ns
        if self.current and stamp == self.stamp:
            return self.current, False
        try:
            cfg = json.loads(self.path.read_text("utf8"))
        except (OSError, ValueError) as e:
            raise ValueError("boot_file") from e
        if not (isinstance(cfg, dict) and all(isinstance(cfg.get(k), str) and cfg[k].strip()
                                              for k in ("device_boot", "host_boot"))):
            raise ValueError("boot_file")
        if self.base["data_source"] == "measured" and (
                cfg["device_boot"] == cfg["host_boot"]
                or {cfg["device_boot"], cfg["host_boot"]} & {SIM["device_boot"], SIM["host_boot"]}):
            # 實測不可用模擬預設 boot 或兩端相同：啟動時就拒絕，避免先宣告就緒再被 Receiver 全部拒收
            raise ValueError("boot_file")
        new = {**self.base, "device_boot": cfg["device_boot"], "host_boot": cfg["host_boot"]}
        if self.current and all(self.current.cfg[k] == new[k] for k in ("device_boot", "host_boot")):
            self.stamp = stamp  # 只是重存檔，內容相同不換代
            return self.current, False
        self.stamp, self.current = stamp, Receiver(new)
        return self.current, True


def topic_ok(cfg):
    """契約 Receiver 能否為此來源產生 topic（v1.1 只定義 simulation、replay）。"""
    try:
        Receiver(cfg).topic("status")
    except KeyError:
        return False
    return True


def separated(db):
    """資料庫所在資料夾對應的來源：data/simulated → simulation，data/measured → measured，其他 → None。"""
    parts = [x.lower() for x in Path(db).resolve().parts]
    for name, src in (("simulated", "simulation"), ("measured", "measured")):
        if any(a == "data" and b == name for a, b in zip(parts, parts[1:])):
            return src
    return None


def boot_line(receiver):
    return {"ok": True, "control": "boot", "device_boot": receiver.cfg["device_boot"],
            "host_boot": receiver.cfg["host_boot"]}


def reject(db, topic, raw, reason, retained=None):
    with db:
        db.execute("INSERT INTO rejects(topic,size,reason,raw_b64) VALUES(?,?,?,?)",
                   (topic, len(raw), reason, base64.b64encode(raw[:RAW_KEEP]).decode()))
    return {"ok": False, "topic": topic, "size": len(raw), "reason": reason, "retained": retained}


def check(m):
    """C 入庫前的補充隔離（契約 Receiver 未擋）：燈具確認必須與命令及光學回饋一致。"""
    if m["kind"] == "event" and m["event_type"] in ("LAMP_ON", "LAMP_OFF") and m["phase"] == "CONFIRMED":
        target = "ON" if m["event_type"] == "LAMP_ON" else "OFF"
        if m["lamp_feedback"] != target or m["lamp_command"] != target:
            raise ValueError("feedback")
    for k in ("seq", "command_seq", "revision", "schedule_version"):
        if isinstance(m.get(k), int) and m[k] > INT64_MAX:
            raise ValueError("seq_range")


def handle(db, receiver, line, now):
    """處理一行輸入，回傳要輸出的結果 dict。任何錯誤都轉成 ok=false，不讓程序結束。"""
    try:
        env = json.loads(line)
        if isinstance(env, dict) and "notify" in env:
            return notify(db, env["notify"])
        topic, raw = str(env["topic"]), base64.b64decode(env["b64"], validate=True)
    except (ValueError, KeyError, TypeError) as e:
        return {"ok": False, "reason": "envelope", "detail": type(e).__name__}
    flag = env.get("retained")
    retained = flag if isinstance(flag, bool) else None
    kind = topic.split("/")[-1]
    # event／command 的保留包或未知旗標一律先隔離，不占事件鍵、不推進命令序號
    if kind in LIVE_ONLY and retained is not False:
        return reject(db, topic, raw, "retained", retained)
    # QoS 1 重送或重啟重放：完全相同的原文已入庫就直接視為已存。
    # Receiver 會記住事件修訂與命令 ID，若再交給它，同一封包會被誤判成 revision/duplicate。
    try:
        known = db.execute("SELECT body FROM messages WHERE body=?", (raw.decode("utf8"),)).fetchone()
    except UnicodeDecodeError:
        known = None
    if known:
        m = json.loads(known[0])
        if topic == receiver.topic(m["kind"]) and m["boot_id"] in (receiver.cfg["device_boot"], receiver.cfg["host_boot"]):
            return result(topic, m, False, retained)
    trial = copy.deepcopy(receiver)  # 提交成功才換上，失敗時原 Receiver 不動
    try:
        m = trial.accept(raw, topic, now, retained is not False)
        check(m)
    except ValidationError as e:
        return reject(db, topic, raw, "schema:" + "/".join(map(str, e.absolute_path)), retained)
    except (ValueError, KeyError, TypeError) as e:
        reason = str(e) if isinstance(e, ValueError) and str(e).isidentifier() else type(e).__name__
        return reject(db, topic, raw, reason, retained)
    body = raw.decode("utf8")
    try:
        with db:
            db.execute("INSERT INTO messages(device,boot,kind,seq,occurred,body,retained) VALUES(?,?,?,?,?,?,?)",
                       (m["device_id"], m["boot_id"], m["kind"], m["seq"], m["timestamp"], body,
                        None if retained is None else int(retained)))
    except OverflowError:
        return reject(db, topic, raw, "seq_range", retained)
    except sqlite3.IntegrityError:
        # 同內容重送（QoS 1 或重啟後重放）視為已存；同鍵不同內容是衝突，要拒收記錄
        if not db.execute("SELECT 1 FROM messages WHERE body=?", (body,)).fetchone():
            return reject(db, topic, raw, "conflict", retained)
        return result(topic, m, False, retained)
    receiver.__dict__.update(trial.__dict__)
    return result(topic, m, True, retained)


def result(topic, m, stored, retained):
    out = {"ok": True, "stored": stored, "retained": retained, "topic": topic, "kind": m["kind"],
           "device": m["device_id"], "boot": m["boot_id"], "seq": m["seq"], "message": m}
    for k in ("event_id", "revision", "command_id"):
        if k in m:
            out[k] = m[k]
    return out


def notify(db, p):
    """D 通知子流程的結果入庫。以 retry_key 為準更新同一筆，保留原事件 ID、分級、重試次數與最終結果。"""
    if not isinstance(p, dict):
        return {"ok": False, "reason": "notify"}
    if "retry_key" not in p and isinstance(p.get("key"), str):  # 舊版子流程只回 key
        try:
            _, event_id, phase, alias = json.loads(p["key"])
            p = {**p, "event_id": event_id, "phase": phase, "recipient_alias": alias, "retry_key": p["key"]}
        except (ValueError, TypeError):
            return {"ok": False, "reason": "notify"}
    need = ("event_id", "phase", "status", "retry_key")
    if not all(isinstance(p.get(k), str) and p[k] for k in need):
        return {"ok": False, "reason": "notify"}
    row = dict(event_id=p["event_id"], phase=p["phase"], recipient_alias=p.get("recipient_alias") or "mock",
               status=p["status"], retry_key=p["retry_key"], outcome=p.get("outcome"), level=p.get("level"),
               mqtt_phase=p.get("mqtt_phase"), revision=p.get("revision"), event_type=p.get("event_type"),
               command_id=p.get("command_id"), created_ms=p.get("created"),
               attempts=json.dumps(p.get("attempts") or [], ensure_ascii=False), text=p.get("text"),
               updated=datetime.now(TPE).replace(microsecond=0).isoformat())
    cols = ",".join(row)
    sets = ",".join(f"{k}=excluded.{k}" for k in row if k not in ("event_id", "phase", "recipient_alias"))
    try:
        with db:
            db.execute(f"INSERT INTO notifications({cols}) VALUES({','.join('?' * len(row))}) "
                       f"ON CONFLICT(event_id,phase,recipient_alias) DO UPDATE SET {sets}", tuple(row.values()))
    except sqlite3.IntegrityError:
        return {"ok": False, "reason": "notify_conflict", "event_id": row["event_id"]}
    return {"ok": True, "control": "notify", "event_id": row["event_id"], "phase": row["phase"],
            "outcome": row["outcome"], "retry_key": row["retry_key"], "status": row["status"]}


def main(argv=None):
    # Windows 中文環境預設 cp950：stderr 也固定 UTF-8，Node-RED 與測試讀中文錯誤訊息才不會解碼失敗
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--clock", choices=("sim", "real"), default="sim",
                    help="sim：config/simulation.json 固定時間（測試）；real：本機時鐘（Node-RED 即時展示）")
    ap.add_argument("--boot-file", help="可信 boot 設定檔；省略時用 config/simulation.json 的固定 boot")
    ap.add_argument("--source", choices=("simulation", "measured"), default="simulation",
                    help="資料來源；measured 須搭配 --boot-file 與 --clock real，資料庫與模擬分開")
    args = ap.parse_args(argv)
    if args.source == "measured" and not (args.boot_file and args.clock == "real"):
        ap.error("--source measured 需要 --boot-file 與 --clock real")
    if separated(args.db) not in (None, args.source):
        ap.error(f"--db {args.db} 不屬於 {args.source} 資料夾")
    base = {**SIM, "data_source": args.source}
    supported = topic_ok(base)
    try:
        db = connect(args.db, args.source)
    except ValueError:
        ap.error(f"--db {args.db} 已是其他來源的資料庫，不可混存 {args.source}")
    source = BootSource(args.boot_file, base) if args.boot_file else None
    receiver = Receiver(base)
    if args.clock == "sim":
        clock = lambda: time(SIM["now"])
    else:  # 命令期限與排程有效期以收到當下的本機時間判斷，固定 +08:00
        clock = lambda: datetime.now(TPE).replace(microsecond=0)
    # Windows 預設 cp950 與 \r\n；固定 UTF-8 與 \n，Node-RED 才能正確逐行切分
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    emit = lambda o: (sys.stdout.write(json.dumps(o, ensure_ascii=False) + "\n"), sys.stdout.flush())

    def refresh():
        nonlocal receiver
        if not source:
            return True
        try:
            receiver, changed = source.receiver()
        except (OSError, ValueError):
            emit({"ok": False, "reason": "boot_file"})  # 設定不可用：不收任何訊息，避免沿用舊 boot
            return False
        if changed:
            emit(boot_line(receiver))
        return True

    if not supported:  # 契約還沒有這個來源的 topic：不推測，全部拒收
        emit({"ok": False, "reason": "source_unsupported", "source": args.source})
    usable = supported and refresh()
    if not source:
        emit(boot_line(receiver))
    stdin = open(sys.stdin.fileno(), encoding="utf8", closefd=False)
    for line in stdin:
        if not line.strip():
            continue
        if source and supported:
            usable = refresh()
        if not usable and '"notify"' not in line:
            emit({"ok": False, "reason": "boot_file" if supported else "source_unsupported"})
            continue
        emit(handle(db, receiver, line, clock()))
    db.close()


if __name__ == "__main__":
    main()
