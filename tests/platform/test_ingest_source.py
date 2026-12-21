"""實測模式隔離：--source measured 的參數檢查、資料夾分開、契約未定義 measured topic 時全部拒收。"""
import base64, json, os, subprocess, sys, tempfile, unittest, importlib.util
from pathlib import Path
from unittest import mock
from contracts.v1.validate import BASE, SIM, Receiver, encode, load, time

spec = importlib.util.spec_from_file_location("ingest", "node-red/storage/ingest.py")
ingest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ingest)

MEASURED = {**SIM, "data_source": "measured"}
# 實測測試專用的可信 boot：不可沿用模擬的 sim-01／host-1，兩端也不可相同（D Receiver 會以 boot_file 拒收）
BENCH = {"device_boot": "c-bench-dev-01", "host_boot": "c-bench-host-01"}
MEASURED_BENCH = {**MEASURED, **BENCH}
CONTRACT_HAS_MEASURED = ingest.topic_ok(MEASURED)
# 2026-12-20 組內決定的實測 topic；D 在契約補上前，測試用這個對應模擬「補好之後」的契約
DECIDED = {"simulation": "sim", "replay": "replay"}


def decided_topic(self, kind):
    root = "guava/esp01" if self.cfg["data_source"] == "measured" else f"guava/{DECIDED[self.cfg['data_source']]}/esp01"
    return f"{root}/{kind}"


def run(args, lines=()):
    return subprocess.run([sys.executable, "node-red/storage/ingest.py", *args], input="".join(x + "\n" for x in lines),
                          capture_output=True, text=True, encoding="utf8", timeout=60,
                          env={**os.environ, "PYTHONPATH": "."})


def msg(topic, kind):
    m = load(BASE / "examples/valid" / (kind + ".json"))
    return json.dumps({"topic": topic, "b64": base64.b64encode(encode(m)).decode(), "retained": False})


class Separated(unittest.TestCase):
    def test_folder_maps_to_source(self):
        self.assertEqual(ingest.separated("data/simulated/output/platform.sqlite"), "simulation")
        self.assertEqual(ingest.separated("data/measured/platform.sqlite"), "measured")
        self.assertEqual(ingest.separated("DATA/Measured/x.sqlite"), "measured")
        self.assertIsNone(ingest.separated("tmp/x.sqlite"))
        self.assertIsNone(ingest.separated("data/measured_old.sqlite"))

    def test_contract_topic_support(self):
        self.assertTrue(ingest.topic_ok(SIM))
        if CONTRACT_HAS_MEASURED:  # D 補上 measured 後，須符合組內決定
            self.assertEqual(Receiver(MEASURED).topic("status"), "guava/esp01/status")


class Args(unittest.TestCase):
    def test_measured_requires_boot_file_and_real_clock(self):
        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d) / "data" / "measured" / "p.sqlite")
            boot = Path(d) / "boot.json"
            boot.write_text(json.dumps({"device_boot": "A", "host_boot": "h"}), encoding="utf8")
            self.assertNotEqual(run(["--source", "measured", "--db", db, "--clock", "real"]).returncode, 0)
            self.assertNotEqual(run(["--source", "measured", "--db", db, "--boot-file", str(boot)]).returncode, 0)

    def test_db_folder_must_match_source(self):
        with tempfile.TemporaryDirectory() as d:
            boot = Path(d) / "boot.json"
            boot.write_text(json.dumps({"device_boot": "A", "host_boot": "h"}), encoding="utf8")
            sim_db = str(Path(d) / "data" / "simulated" / "p.sqlite")
            meas_db = str(Path(d) / "data" / "measured" / "p.sqlite")
            p = run(["--source", "measured", "--db", sim_db, "--clock", "real", "--boot-file", str(boot)])
            self.assertNotEqual(p.returncode, 0)
            self.assertIn("measured", p.stderr)
            self.assertNotEqual(run(["--db", meas_db]).returncode, 0)
            self.assertFalse(Path(sim_db).exists())
            self.assertFalse(Path(meas_db).exists())


class MeasuredUnsupported(unittest.TestCase):
    @unittest.skipIf(CONTRACT_HAS_MEASURED, "契約已定義 measured topic")
    def test_all_rejected_until_contract_defines_topic(self):
        with tempfile.TemporaryDirectory() as d:
            boot = Path(d) / "boot.json"
            boot.write_text(json.dumps({"device_boot": "sim-01", "host_boot": "host-1"}), encoding="utf8")
            db = Path(d) / "data" / "measured" / "p.sqlite"
            db.parent.mkdir(parents=True)
            # 不論標 sim 或猜測的實測 topic，都不入庫
            p = run(["--source", "measured", "--db", str(db), "--clock", "real", "--boot-file", str(boot)],
                    [msg("guava/sim/esp01/telemetry", "telemetry"), msg("guava/meas/esp01/telemetry", "telemetry")])
            self.assertEqual(p.returncode, 0, p.stderr)
            outs = [json.loads(x) for x in p.stdout.splitlines()]
            self.assertEqual(outs[0], {"ok": False, "reason": "source_unsupported", "source": "measured"})
            self.assertFalse(any(o.get("control") == "boot" for o in outs))
            self.assertEqual([o["reason"] for o in outs[1:]], ["source_unsupported"] * 2)
            import sqlite3
            c = sqlite3.connect(db)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM messages").fetchone()[0], 0)
            c.close()

    def test_simulation_default_unchanged(self):
        with tempfile.TemporaryDirectory() as d:
            p = run(["--db", str(Path(d) / "x.sqlite")], [msg("guava/sim/esp01/telemetry", "telemetry")])
            outs = [json.loads(x) for x in p.stdout.splitlines()]
            self.assertEqual(outs[0]["control"], "boot")
            self.assertTrue(outs[1]["ok"] and outs[1]["stored"], outs[1])


class DbLock(unittest.TestCase):
    def test_db_locked_to_one_source(self):
        with tempfile.TemporaryDirectory() as d:
            sim, meas = Path(d) / "s.sqlite", Path(d) / "m.sqlite"
            ingest.connect(sim).close()
            ingest.connect(meas, "measured").close()
            with self.assertRaises(ValueError):
                ingest.connect(sim, "measured")
            with self.assertRaises(ValueError):
                ingest.connect(meas)
            db = ingest.connect(meas, "measured")
            t = load(BASE / "examples/valid/telemetry.json")   # data_source simulation
            import sqlite3
            with self.assertRaises(sqlite3.IntegrityError), db:
                db.execute("INSERT INTO messages(device,boot,kind,seq,body) VALUES('esp01','b','telemetry',1,?)",
                           (json.dumps(t),))
            db.close()


class MeasuredReady(unittest.TestCase):
    """C 端已就緒：契約提供 guava/esp01/ 後，實測訊息入庫、模擬 topic 或標記被拒。"""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = ingest.connect(Path(self.tmp.name) / "data" / "measured" / "p.sqlite", "measured")
        self.patch = None if CONTRACT_HAS_MEASURED else mock.patch.object(Receiver, "topic", decided_topic)
        if self.patch:
            self.patch.start()
        self.r = Receiver(MEASURED_BENCH)

    def tearDown(self):
        if self.patch:
            self.patch.stop()
        self.db.close()
        self.tmp.cleanup()

    def send(self, topic, m):
        raw = encode(m)
        line = json.dumps({"topic": topic, "b64": base64.b64encode(raw).decode(), "retained": False})
        return ingest.handle(self.db, self.r, line, time(SIM["now"]))

    def test_measured_stored_sim_rejected(self):
        t = {**load(BASE / "examples/valid/telemetry.json"), "boot_id": BENCH["device_boot"]}
        # 負向案例必須因 route 被拒，不能因為 boot 等其他原因剛好被拒
        sim_label = self.send("guava/esp01/telemetry", t)                       # 標 simulation 卻走實測 topic
        self.assertEqual(sim_label["reason"], "route", sim_label)
        t_meas = {**t, "data_source": "measured"}
        wrong_topic = self.send("guava/sim/esp01/telemetry", t_meas)            # 實測標記走模擬 topic
        self.assertEqual(wrong_topic["reason"], "route", wrong_topic)
        old_boot = self.send("guava/esp01/telemetry", {**t_meas, "boot_id": "c-bench-dev-00"})  # 舊 boot
        self.assertEqual(old_boot["reason"], "boot", old_boot)
        out = self.send("guava/esp01/telemetry", t_meas)
        self.assertTrue(out["ok"] and out["stored"], out)
        rows = self.db.execute("SELECT kind, json_extract(body,'$.data_source') FROM messages").fetchall()
        self.assertEqual(rows, [("telemetry", "measured")])
        bad = self.db.execute("SELECT reason FROM rejects ORDER BY rowid").fetchall()
        self.assertEqual(bad, [("route",), ("route",), ("boot",)])

    @unittest.skipUnless(CONTRACT_HAS_MEASURED, "舊契約尚無實測 boot 檢查")
    def test_sim_boot_rejected_by_receiver(self):
        """正式 Receiver 不放寬：用模擬 boot 設定實測，D Receiver 一律以 boot_file 拒收。"""
        t = {**load(BASE / "examples/valid/telemetry.json"), "data_source": "measured", "boot_id": SIM["device_boot"]}
        r = Receiver(MEASURED)
        out = ingest.handle(self.db, r, json.dumps({"topic": "guava/esp01/telemetry", "retained": False,
                                                    "b64": base64.b64encode(encode(t)).decode()}), time(SIM["now"]))
        self.assertEqual(out["reason"], "boot_file", out)


@unittest.skipUnless(CONTRACT_HAS_MEASURED, "契約尚未定義 measured topic")
class MeasuredBootFile(unittest.TestCase):
    """啟動器先擋不可用的實測 boot：不宣告就緒；缺檔時不沿用舊身分。"""
    def start(self, d, boot, lines=()):
        f = Path(d) / "boot.json"
        if boot is not None:
            f.write_text(json.dumps(boot), encoding="utf8")
        db = Path(d) / "data" / "measured" / "p.sqlite"
        p = run(["--source", "measured", "--db", str(db), "--clock", "real", "--boot-file", str(f)], lines)
        self.assertEqual(p.returncode, 0, p.stderr)
        return [json.loads(x) for x in p.stdout.splitlines()]

    def test_bad_boot_never_ready(self):
        for boot in ({"device_boot": "sim-01", "host_boot": "host-1"},          # 模擬預設
                     {"device_boot": "c-bench-dev-01", "host_boot": "host-1"},  # 一端是模擬預設
                     {"device_boot": "same", "host_boot": "same"},              # 兩端相同
                     {"device_boot": " ", "host_boot": "c-bench-host-01"},      # 空白
                     None):                                                     # 缺檔
            with self.subTest(boot=boot), tempfile.TemporaryDirectory() as d:
                outs = self.start(d, boot, [msg("guava/esp01/telemetry", "telemetry")])
                self.assertFalse(any(o.get("control") == "boot" for o in outs), outs)
                self.assertEqual({o["reason"] for o in outs}, {"boot_file"}, outs)

    def test_bench_boot_ready(self):
        with tempfile.TemporaryDirectory() as d:
            outs = self.start(d, BENCH)
            self.assertEqual(outs, [{"ok": True, "control": "boot", **BENCH}])


if __name__ == "__main__":
    unittest.main()
