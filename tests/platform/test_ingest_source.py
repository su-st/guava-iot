"""實測模式隔離：--source measured 的參數檢查、資料夾分開、契約未定義 measured topic 時全部拒收。"""
import base64, json, os, subprocess, sys, tempfile, unittest, importlib.util
from pathlib import Path
from contracts.v1.validate import BASE, SIM, encode, load

spec = importlib.util.spec_from_file_location("ingest", "node-red/storage/ingest.py")
ingest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ingest)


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
        # 契約 v1.1 Receiver.topic 只定義 simulation、replay
        self.assertFalse(ingest.topic_ok({**SIM, "data_source": "measured"}))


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


if __name__ == "__main__":
    unittest.main()
