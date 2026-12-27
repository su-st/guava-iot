import base64, csv, io, json, sqlite3, tempfile, unittest, importlib.util
from contextlib import closing, redirect_stdout
from pathlib import Path
from contracts.v1.validate import BASE, encode, load

spec = importlib.util.spec_from_file_location("query", "node-red/storage/query.py")
query = importlib.util.module_from_spec(spec)
spec.loader.exec_module(query)
SCHEMA = Path("node-red/storage/schema.sql").read_text("utf8")


def seed(path):
    """六種有效範例各一筆，時間錯開；另加一筆拒收。"""
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA)
        for i, name in enumerate(("telemetry", "status", "event", "command", "ack", "schedule")):
            m = load(BASE / f"examples/valid/{name}.json")
            occurred = f"2026-12-22T17:{10 + i:02d}:00+08:00"
            db.execute("INSERT INTO messages(device,boot,kind,seq,occurred,received,body) VALUES(?,?,?,?,?,?,?)",
                       (m["device_id"], m["boot_id"], m["kind"], m["seq"], occurred,
                        f"2026-12-22 09:{10 + i:02d}:01", encode(m).decode()))
        db.execute("INSERT INTO rejects(received,topic,size,reason,raw_b64) VALUES(?,?,?,?,?)",
                   ("2026-12-22 09:30:00", "guava/sim/esp01/status", 3, "route", "e30="))


def run(db, q):
    out = io.StringIO()
    arg = base64.b64encode(json.dumps(q).encode()).decode()
    with redirect_stdout(out):
        code = query.main(["--db", str(db), "--q", arg])
    return code, json.loads(out.getvalue())


class Query(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "p.sqlite"
        seed(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_all_newest_first_with_rejects(self):
        code, r = run(self.db, {"kind": "all"})
        self.assertEqual(code, 0)
        self.assertEqual(r["count"], 7)
        self.assertEqual(r["rows"][0]["kind"], "reject")  # 17:30 台灣時間最新
        self.assertEqual(r["rows"][0]["occurred"], "2026-12-22T17:30:00+08:00")
        self.assertEqual([x["kind"] for x in r["rows"][1:]],
                         ["schedule", "ack", "command", "event", "status", "telemetry"])

    def test_kind_and_range(self):
        _, r = run(self.db, {"kind": "telemetry"})
        self.assertEqual([x["kind"] for x in r["rows"]], ["telemetry"])
        self.assertIn("1850 ADC", r["rows"][0]["summary"])
        _, r = run(self.db, {"since": "2026-12-22T17:11", "until": "2026-12-22T17:13"})
        self.assertEqual([x["kind"] for x in r["rows"]], ["command", "event", "status"])  # until 含整分鐘

    def test_limit_truncates(self):
        _, r = run(self.db, {"limit": 2})
        self.assertEqual((r["count"], r["truncated"]), (2, True))

    def test_bad_params_rejected(self):
        for q, reason in (({"kind": "x;rm"}, "kind"), ({"since": "2026-12-22 17:00"}, "since"),
                          ({"limit": 0}, "limit"), ({"limit": 99999}, "limit"), ({"limit": True}, "limit"),
                          ({"since": "2026-12-23T00:00", "until": "2026-12-22T00:00"}, "range")):
            code, r = run(self.db, q)
            self.assertEqual((code, r["ok"], r["reason"]), (1, False, reason), q)

    def test_missing_db(self):
        code, r = run(Path(self.tmp.name) / "none.sqlite", {})
        self.assertEqual((code, r["reason"]), (1, "db"))
        self.assertFalse((Path(self.tmp.name) / "none.sqlite").exists())

    def test_read_only(self):
        with closing(query.connect(self.db)) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM messages")

    def test_csv_matches_demo_columns(self):
        out = Path(self.tmp.name) / "m.csv"
        with redirect_stdout(io.StringIO()):
            self.assertEqual(query.main(["--db", str(self.db), "--csv", str(out)]), 0)
        with out.open(encoding="utf8", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(tuple(rows[0].keys()), query.CSV_COLS)
        self.assertEqual(len(rows), 6)  # 拒收不進 CSV
        self.assertEqual(rows[0]["kind"], "telemetry")  # 由舊到新
        for row in rows:
            self.assertEqual(json.loads(row["body"])["data_source"], "simulation")


if __name__ == "__main__":
    unittest.main()
