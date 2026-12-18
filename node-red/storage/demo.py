"""僅對固定模擬資料庫操作，無網路。"""
import csv, sqlite3
from pathlib import Path
from contextlib import closing
from contracts.v1.validate import BASE, SIM, Receiver, encode, load, time

def store(db, receiver, raw, topic, now):
    m = receiver.accept(raw,topic,now)
    db.execute("INSERT INTO messages(device,boot,kind,seq,occurred,body) VALUES(?,?,?,?,?,?)",
               (m["device_id"],m["boot_id"],m["kind"],m["seq"],m["timestamp"],raw.decode()))
    return m

def demo(directory):
    directory.mkdir(parents=True,exist_ok=True)
    db_path = directory/"simulation.sqlite"
    receiver = Receiver()
    with closing(sqlite3.connect(db_path)) as db, db:
        db.executescript(Path(__file__).with_name("schema.sql").read_text("utf8"))
        for path in sorted((BASE/"examples/valid").glob("*.json")):
            raw = encode(load(path))
            try:
                store(db, receiver, raw, receiver.topic(path.stem),time(SIM["now"]))
            except sqlite3.IntegrityError:
                if not db.execute("SELECT 1 FROM messages WHERE body=?",(raw.decode(),)).fetchone():
                    raise
    with closing(sqlite3.connect(db_path)) as db:
        rows = db.execute("SELECT device,boot,kind,seq,occurred,received,body FROM messages ORDER BY id")
        with (directory/"messages.csv").open("w",encoding="utf8",newline="") as out:
            writer = csv.writer(out)
            writer.writerow([col[0] for col in rows.description])
            writer.writerows(rows)
        return db.execute("SELECT count(*) FROM messages").fetchone()[0]

if __name__=="__main__":
    print("simulation",demo(Path("data/simulated/output")))
