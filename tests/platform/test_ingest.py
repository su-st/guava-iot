"""C 入庫程序測試：正常六種訊息、重送去重、契約反例拒收、封裝錯誤與常駐程序收發。"""
import base64, json, sqlite3, subprocess, sys, tempfile, unittest, importlib.util
from pathlib import Path
from contracts.v1.validate import BASE, SIM, Receiver, encode, load, time

spec = importlib.util.spec_from_file_location("ingest", "node-red/storage/ingest.py")
ingest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ingest)

NOW = time(SIM["now"])
KINDS = ("telemetry", "event", "status", "schedule", "command", "ack")


def line(topic, raw, retained=False):
    return json.dumps({"topic": topic, "b64": base64.b64encode(raw).decode(), "retained": retained})


class Ingest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = ingest.connect(Path(self.tmp.name) / "t.sqlite")
        self.r = Receiver()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def send(self, m, kind=None, retained=False):
        raw = m if isinstance(m, bytes) else encode(m)
        return ingest.handle(self.db, self.r, line(self.r.topic(kind or m["kind"]), raw, retained), NOW)

    def count(self, table):
        return self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def test_valid_and_redelivery(self):
        for k in KINDS:
            out = self.send(load(BASE / "examples/valid" / (k + ".json")))
            self.assertTrue(out["ok"] and out["stored"], (k, out))
            self.assertEqual(out["kind"], k)
        self.assertEqual(self.count("messages"), 6)
        # QoS 1 重送：六種都要視為已存，事件與命令不可被 Receiver 誤判為 revision/duplicate 拒收
        for k in KINDS:
            out = self.send(load(BASE / "examples/valid" / (k + ".json")))
            self.assertEqual((out["ok"], out["stored"]), (True, False), (k, out))
        self.assertEqual(self.count("messages"), 6)
        self.assertEqual(self.count("rejects"), 0)

    def test_raw_body_kept_exactly(self):
        raw = encode(load(BASE / "examples/valid/event.json"))
        self.send(raw, "event")
        body = self.db.execute("SELECT body FROM messages").fetchone()[0]
        self.assertEqual(body.encode("utf8"), raw)

    def test_contract_rejects_are_isolated(self):
        files = sorted((BASE / "examples/invalid").glob("*/*.json"))
        self.assertGreaterEqual(len(files), 20)
        for p in files:
            m = load(p)
            kind = m.get("kind") if m.get("kind") in KINDS else "event"
            with self.subTest(case=p.parent.name + "/" + p.stem):
                out = self.send(m, kind)
                self.assertFalse(out["ok"])
                if p.parent.name == "semantic":
                    self.assertEqual(out["reason"], p.stem)
                else:
                    self.assertTrue(out["reason"].startswith("schema") or out["reason"] in ("route", "size"), out)
        self.assertEqual(self.count("messages"), 0)
        self.assertEqual(self.count("rejects"), len(files))

    def test_conflict_same_key_different_body(self):
        m = load(BASE / "examples/valid/telemetry.json")
        self.send(m)
        changed = json.loads(json.dumps(m))
        changed["temperature_c"] = 99 if m.get("temperature_c") != 99 else 98
        out = self.send(changed)
        self.assertEqual((out["ok"], out.get("reason")), (False, "conflict"))
        self.assertEqual(self.count("messages"), 1)

    def test_wrong_topic_and_bad_envelope(self):
        m = load(BASE / "examples/valid/telemetry.json")
        out = ingest.handle(self.db, self.r, line("guava/esp01/telemetry", encode(m)), NOW)
        self.assertEqual(out["reason"], "route")  # 正式 topic 不接受模擬資料
        for bad in ("not json", "{}", json.dumps({"topic": "x", "b64": "@@"})):
            self.assertEqual(ingest.handle(self.db, self.r, bad, NOW)["reason"], "envelope")
        out = self.send(b"\xff\xfe", "telemetry")
        self.assertFalse(out["ok"])
        self.assertEqual(self.count("messages"), 0)

    def test_daemon_roundtrip(self):
        """以子程序模擬 Node-RED daemon 節點：逐行送入，逐行收到結果，程序不因錯誤結束。"""
        db = Path(self.tmp.name) / "d.sqlite"
        lines = [line(self.r.topic(k), encode(load(BASE / "examples/valid" / (k + ".json")))) for k in KINDS]
        lines.insert(2, "garbage")
        p = subprocess.run([sys.executable, "node-red/storage/ingest.py", "--db", str(db)],
                           input="\n".join(lines) + "\n", capture_output=True, text=True,
                           encoding="utf8", timeout=60, env={**__import__("os").environ, "PYTHONPATH": "."})
        self.assertEqual(p.returncode, 0, p.stderr)
        outs = [json.loads(x) for x in p.stdout.splitlines()]
        self.assertEqual(outs.pop(0)["control"], "boot")  # 啟動時先宣告目前採用的 boot
        self.assertEqual(len(outs), 7)
        self.assertEqual([o["ok"] for o in outs].count(True), 6)
        c = sqlite3.connect(db)
        try:
            self.assertEqual(c.execute("SELECT count(*) FROM messages").fetchone()[0], 6)
        finally:
            c.close()  # Windows 不關連線會鎖住暫存檔


if __name__ == "__main__":
    unittest.main()
