"""build_ui.py 的來源模式與 make_site.py 的站台隔離：實測不混入模擬裝置、資料庫分開、保留 start.ps1 的 port。"""
import json, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLATFORM = ROOT / "node-red/platform.json"


def build(*args):
    d = tempfile.mkdtemp()
    target = Path(d) / "flows.json"
    shutil.copy(PLATFORM, target)
    p = subprocess.run([sys.executable, "node-red/ui/build_ui.py", str(target), *args], cwd=ROOT,
                       capture_output=True, text=True, encoding="utf8")
    flows = json.loads(target.read_text(encoding="utf8")) if p.returncode == 0 else None
    shutil.rmtree(d)
    return p, flows


def node(flows, nid):
    return next(n for n in flows if n["id"] == nid)


class Guards(unittest.TestCase):
    def test_rejected_combinations(self):
        for args in (["--source", "measured", "--boot-file", "b.json"],
                     ["--source", "measured", "--topic-root", "guava/esp01/"],
                     ["--source", "measured", "--boot-file", "b.json", "--topic-root", "guava/sim/esp01/"],
                     ["--source", "measured", "--boot-file", "b.json", "--topic-root", "guava/esp01/", "--clock", "sim"],
                     ["--source", "measured", "--boot-file", "b.json", "--topic-root", "guava/esp01/",
                      "--db", "data/simulated/output/x.sqlite"],
                     ["--db", "data/measured/x.sqlite"],
                     ["--topic-root", "guava/esp01"], ["--topic-root", "guava/#/esp01/"]):
            p, _ = build(*args)
            self.assertNotEqual(p.returncode, 0, args)


class Measured(unittest.TestCase):
    def test_measured_site(self):
        p, f = build("--source", "measured", "--boot-file", "b.json", "--topic-root", "guava/esp01/")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(node(f, "c100000000000002")["topic"], "guava/esp01/#")
        self.assertTrue(node(f, "c300000000000000")["disabled"])  # C 模擬裝置停用
        args = node(f, "c100000000000004")["args"]
        self.assertIn("--db data/measured/platform.sqlite", args)
        self.assertIn("--source measured", args)
        self.assertIn("--clock real", args)
        cmd = node(f, "c200000000000040")["func"]
        self.assertIn("data_source: 'measured'", cmd)
        self.assertIn("topic: 'guava/esp01/command'", cmd)
        self.assertNotIn("guava/sim/", cmd)
        diag = next(n for n in f if n.get("name") == "設備診斷卡")["format"]
        self.assertIn("guava/esp01/#", diag)
        self.assertNotIn("__ROOT__", json.dumps(f, ensure_ascii=False))

    def test_simulation_default_unchanged_topics(self):
        p, f = build()
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(node(f, "c100000000000002")["topic"], "guava/sim/esp01/#")
        self.assertFalse(node(f, "c300000000000000")["disabled"])
        self.assertIn("data/simulated/output/platform.sqlite", node(f, "c100000000000004")["args"])
        self.assertIn("C 的模擬裝置產生", json.dumps(f, ensure_ascii=False))

    def test_joint_note_when_sim_device_off(self):
        p, f = build("--no-sim-device", "--boot-file", "b.json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("C 模擬裝置已停用", json.dumps(f, ensure_ascii=False))


class Site(unittest.TestCase):
    def run_site(self, *args):
        return subprocess.run([sys.executable, "node-red/ui/make_site.py", *args], cwd=ROOT,
                              capture_output=True, text=True, encoding="utf8")

    def test_reserved_ports_and_name(self):
        for args in (["--name", "t1", "--ui-port", "1880", "--broker-port", "1884"],
                     ["--name", "t1", "--ui-port", "1881", "--broker-port", "1883"],
                     ["--name", "run", "--ui-port", "1881", "--broker-port", "1884"],
                     ["--name", "../x", "--ui-port", "1881", "--broker-port", "1884"]):
            self.assertNotEqual(self.run_site(*args).returncode, 0, args)

    def test_site_isolated(self):
        site = ROOT / ".venv/nr-unittest"
        try:
            p = self.run_site("--name", "unittest", "--ui-port", "1899", "--broker-port", "1898")
            self.assertEqual(p.returncode, 0, p.stderr)
            f = json.loads((site / "flows.json").read_text(encoding="utf8"))
            b = next(n for n in f if n["type"] == "mqtt-broker")
            self.assertEqual((b["broker"], b["port"], b["clientid"]), ("127.0.0.1", "1898", "guava-unittest"))
            js = (site / "settings.js").read_text(encoding="utf8")
            self.assertRegex(js, r'uiHost: "127\.0\.0\.1"')
            self.assertRegex(js, r"uiPort: 1899")
        finally:
            shutil.rmtree(site, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
