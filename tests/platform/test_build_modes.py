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
        for args in (["--source", "measured", "--topic-root", "guava/esp01/"],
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
        p, f = build("--source", "measured", "--boot-file", "b.json")   # 組內決定實測 topic 預設 guava/esp01/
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


class CommandLock(unittest.TestCase):
    """實測預設未授權燈控：命令節點直接丟棄、按鈕停用；--allow-command 才放行。模擬不受影響。"""
    def mk(self, flows):
        return next(n for n in flows if n.get("type") == "function" and "網頁只提出請求" in n.get("func", ""))

    def btn(self, flows):
        return [n["format"] for n in flows if n.get("type") == "ui-template" and "send({ payload: b.op })" in n.get("format", "")]

    def test_measured_locked_by_default(self):
        p, f = build("--source", "measured", "--boot-file", "b.json")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("if (true) return null;", self.mk(f)["func"])
        self.assertTrue(self.btn(f) and all(':disabled="busy || true ||' in x for x in self.btn(f)))

    def test_allow_command_and_simulation(self):
        for args in (("--source", "measured", "--boot-file", "b.json", "--allow-command", "--manual-on-seconds", "120"), ()):
            p, f = build(*args)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn("if (false) return null;", self.mk(f)["func"])
            self.assertTrue(all(':disabled="busy || false ||' in x for x in self.btn(f)))


class ManualLease(unittest.TestCase):
    """開燈租期照 D 的 manual_max_s，實測開放燈控時必須明確指定，不沿用預設。"""
    def test_required_and_range(self):
        m = ("--source", "measured", "--boot-file", "b.json", "--allow-command")
        for args in (m, (*m, "--manual-on-seconds", "600"), ("--manual-on-seconds", "29")):
            self.assertNotEqual(build(*args)[0].returncode, 0, args)

    def test_seconds_reach_command_and_text(self):
        p, f = build("--manual-on-seconds", "90")
        self.assertEqual(p.returncode, 0, p.stderr)
        text = json.dumps(f, ensure_ascii=False)
        self.assertIn("(op === 'ON' ? 90 : 600) * 1000", text)
        self.assertIn("手動開燈最長 1 分 30 秒，手動關燈最長 10 分鐘", text)
        for mark in ("__ON_S__", "__OFF_S__", "__ON_TXT__", "__REASON__", "__TRIGGER__", "__SCHEDULE__"):
            self.assertNotIn(mark, text)


class GapLatch(unittest.TestCase):
    """OUTBOX_GAP、RECONCILE 記為本次開機曾發生，LOCKED 不覆蓋，換代清除。"""
    def test_state_code(self):
        p, f = build("--source", "measured", "--boot-file", "b.json")
        st = next(n for n in f if n.get("type") == "function" and "p.gaps" in n.get("func", ""))["func"]
        self.assertIn("p.statusSeq = -1; p.gaps = {};", st)          # 換代清除
        self.assertIn("if (GAP_TXT[m.error])", st)                     # 只在缺口值時記錄，其他值不清除
        self.assertNotIn("delete p.gaps", st)


class Broker(unittest.TestCase):
    def run_mb(self, *args):
        d = tempfile.mkdtemp()
        p = subprocess.run([sys.executable, "node-red/ui/make_broker.py", "--out", d, *args], cwd=ROOT,
                           capture_output=True, text=True, encoding="utf8")
        out = {f.name: f.read_text(encoding="utf8") for f in Path(d).iterdir()}
        shutil.rmtree(d)
        return p, out

    def test_rejects_non_private_and_1883(self):
        for args in (["--lan-ip", "0.0.0.0"], ["--lan-ip", "8.8.8.8"], ["--lan-ip", "26.10.20.30"],
                     ["--lan-ip", "abc"], ["--lan-ip", "192.168.1.5", "--port", "1883"]):
            p, out = self.run_mb(*args)
            self.assertNotEqual(p.returncode, 0, args)
            self.assertEqual(out, {}, args)

    def test_least_privilege(self):
        p, out = self.run_mb("--lan-ip", "192.168.1.5")
        self.assertEqual(p.returncode, 0, p.stderr)
        conf, acl = out["mosquitto-measured.conf"], out["mosquitto-measured.acl"]
        self.assertIn("allow_anonymous false", conf)
        self.assertNotIn("0.0.0.0", conf)
        self.assertEqual(re.findall(r"^listener .*", conf, re.M), ["listener 1884 127.0.0.1", "listener 1884 192.168.1.5"])
        self.assertNotIn("sim", acl.replace("# measured only", ""))
        self.assertNotIn("readwrite", acl)
        self.assertNotIn("#", "\n".join(l for l in acl.splitlines() if l.startswith("topic")))
        dev, plat = acl.split("user guava-platform")
        plat, sched = plat.split("user guava-scheduler")
        self.assertEqual(sched.split("\n", 1)[1].strip(), "topic write guava/esp01/schedule")   # 只能發排程
        self.assertIn("topic read guava/esp01/command", dev)
        self.assertNotIn("topic write guava/esp01/command", dev)
        self.assertIn("# lamp control not authorized: topic write guava/esp01/command", plat)
        self.assertNotIn("schedule", plat)
        p, out = self.run_mb("--lan-ip", "192.168.1.5", "--allow-command")
        self.assertIn("\ntopic write guava/esp01/command", out["mosquitto-measured.acl"].split("user guava-platform")[1])


if __name__ == "__main__":
    unittest.main()
