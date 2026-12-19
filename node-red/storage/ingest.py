"""C 平台 MQTT 入庫程序：由 Node-RED daemon 節點常駐啟動，經標準輸入輸出逐行交換 JSON。

輸入一行：{"topic": str, "b64": 原始 bytes 的 base64, "retained": bool}
輸出一行：{"ok": true, "stored": bool, "kind", "device", "seq", ...} 或 {"ok": false, "reason": str, ...}

- 驗證一律交給 contracts.v1.validate.Receiver（D 的契約），本檔不重寫規則。
- 同一程序保留 Receiver 狀態（命令序號、事件修訂、排程版本），重啟後由資料庫唯一鍵擋重複。
- 每筆入庫為單一交易；拒收封包另記 rejects 表，不進 messages，不往下游送。
- 僅支援 simulation，正式 topic 與實測資料不在此版範圍。無網路連線。
"""
import argparse, base64, json, sqlite3, sys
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


def connect(path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path)
    db.executescript(SCHEMA.read_text("utf8"))
    return db


def reject(db, topic, raw, reason):
    with db:
        db.execute("INSERT INTO rejects(topic,size,reason,raw_b64) VALUES(?,?,?,?)",
                   (topic, len(raw), reason, base64.b64encode(raw[:RAW_KEEP]).decode()))
    return {"ok": False, "topic": topic, "size": len(raw), "reason": reason}


def handle(db, receiver, line, now):
    """處理一行輸入，回傳要輸出的結果 dict。任何錯誤都轉成 ok=false，不讓程序結束。"""
    try:
        env = json.loads(line)
        topic, raw = str(env["topic"]), base64.b64decode(env["b64"], validate=True)
        retained = bool(env.get("retained", False))
    except (ValueError, KeyError, TypeError) as e:
        return {"ok": False, "reason": "envelope", "detail": type(e).__name__}
    # QoS 1 重送或重啟重放：完全相同的原文已入庫就直接視為已存。
    # Receiver 會記住事件修訂與命令 ID，若再交給它，同一封包會被誤判成 revision/duplicate。
    try:
        known = db.execute("SELECT body FROM messages WHERE body=?", (raw.decode("utf8"),)).fetchone()
    except UnicodeDecodeError:
        known = None
    if known:
        m = json.loads(known[0])
        if topic == receiver.topic(m["kind"]):
            return result(topic, m, stored=False)
    try:
        m = receiver.accept(raw, topic, now, retained)
    except ValidationError as e:
        return reject(db, topic, raw, "schema:" + "/".join(map(str, e.absolute_path)))
    except (ValueError, KeyError, TypeError) as e:
        reason = str(e) if isinstance(e, ValueError) and str(e).isidentifier() else type(e).__name__
        return reject(db, topic, raw, reason)
    body = raw.decode("utf8")
    try:
        with db:
            db.execute("INSERT INTO messages(device,boot,kind,seq,occurred,body) VALUES(?,?,?,?,?,?)",
                       (m["device_id"], m["boot_id"], m["kind"], m["seq"], m["timestamp"], body))
        stored = True
    except sqlite3.IntegrityError:
        # 同內容重送（QoS 1 或重啟後重放）視為已存；同鍵不同內容是衝突，要拒收記錄
        if not db.execute("SELECT 1 FROM messages WHERE body=?", (body,)).fetchone():
            return reject(db, topic, raw, "conflict")
        stored = False
    return result(topic, m, stored)


def result(topic, m, stored):
    out = {"ok": True, "stored": stored, "topic": topic, "kind": m["kind"],
           "device": m["device_id"], "seq": m["seq"], "message": m}
    for k in ("event_id", "revision", "command_id"):
        if k in m:
            out[k] = m[k]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--clock", choices=("sim", "real"), default="sim",
                    help="sim：config/simulation.json 固定時間（測試）；real：本機時鐘（Node-RED 即時展示）")
    args = ap.parse_args(argv)
    db, receiver = connect(args.db), Receiver()
    if args.clock == "sim":
        clock = lambda: time(SIM["now"])
    else:  # 命令期限與排程有效期以收到當下的本機時間判斷，固定 +08:00
        clock = lambda: datetime.now(TPE).replace(microsecond=0)
    # Windows 預設 cp950 與 \r\n；固定 UTF-8 與 \n，Node-RED 才能正確逐行切分
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    stdin = open(sys.stdin.fileno(), encoding="utf8", closefd=False)
    for line in stdin:
        if line.strip():
            sys.stdout.write(json.dumps(handle(db, receiver, line, clock()), ensure_ascii=False) + "\n")
            sys.stdout.flush()
    db.close()


if __name__ == "__main__":
    main()
