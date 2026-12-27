"""v3 頁面的資料查詢與安裝程式：不補零、原因詞、燈控鎖定、LINE 規則不收就停下。"""
import base64, json, subprocess, sys, tempfile, unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "node-red/ui"), str(ROOT / "node-red/storage")]
import v3, v3_site



def site(cmd="if (false) return null;", args="ingest.py --source measured --db data/x.sqlite", lease="300 : 600"):
    return [{"id": v3_site.CMD_ID, "type": "function", "func": f"{cmd}\nconst e = now + (op === 'ON' ? {lease}) * 1000;"},
            {"id": v3_site.DAEMON, "type": "daemon", "args": args},
            {"id": v3_site.STATE_ID, "type": "function", "wires": [["a"], []]}]


class Words(unittest.TestCase):
    def test_four_words(self):
        for code, word in {"SUNSET_REACHED": "日落", "DARK_CONFIRMED": "光照", "BRIGHT_CONFIRMED": "光照", "CWA_S0": "備援", "MANUAL": "手動"}.items():
            self.assertEqual(v3.reason(code), word)
        self.assertEqual(v3.reason("SAFETY_LOCK"), "鎖定")       # 保護動作不硬套四個詞
        self.assertIsNone(v3.reason(None))


class Site(unittest.TestCase):
    def func(self, flows, name):
        add, locked, source = v3_site.nodes("<p>", flows, "s", "mock")
        return next(n for n in add if n.get("name") == name), locked, source

    def test_locked_site_refuses_command(self):
        n, locked, source = self.func(site("if (true) return null;"), "燈控把關")
        self.assertTrue(locked); self.assertEqual(source, "measured")
        self.assertIn("if (true) return no(403, 'locked')", n["func"])
        self.assertIn("if (false) return no(403", self.func(site(), "燈控把關")[0]["func"])

    def test_guard_runs(self):
        js = self.func(site(), "燈控把關")[0]["func"]
        run = lambda h, op: json.loads(subprocess.run(["node", "-e", "const f=new Function('msg',process.argv[1]);const r=f(JSON.parse(process.argv[2]));console.log(JSON.stringify([!!r[0],r[1].statusCode||200]))",
              js, json.dumps({"req": {"headers": h}, "payload": {"op": op}})], capture_output=True, text=True).stdout)
        good = {"origin": "http://127.0.0.1:1882", "host": "127.0.0.1:1882", "content-type": "application/json"}
        self.assertEqual(run(good, "ON"), [True, 200])
        self.assertEqual(run(good, "REBOOT"), [False, 400])
        self.assertEqual(run({**good, "origin": "http://other"}, "ON"), [False, 403])
        self.assertEqual(run({**good, "content-type": "text/plain"}, "ON"), [False, 403])

    def test_manual_on_must_be_300_when_measured(self):
        with self.assertRaises(SystemExit):
            self.func(site(lease="600 : 600"), "燈控把關")

    def test_line_rejects_policy_without_measured(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "line_test.cjs").write_text("", encoding="utf8"); Path(d, "subflow.json").write_text("{}", encoding="utf8")
            Path(d, "policy.cjs").write_text("exports.register=()=>({reason:'ISOLATION'})", encoding="utf8")
            with self.assertRaisesRegex(SystemExit, "ISOLATION"):
                v3_site.line_nodes(d, "dev-" + "0" * 32)


class Query(unittest.TestCase):
    def test_records_need_range(self):
        q = base64.b64encode(json.dumps({"since": None, "until": None}).encode()).decode()
        with self.assertRaises(ValueError):
            v3.records(None, q)


class Calibration(unittest.TestCase):
    def next_dark(self, mins):
        sun = {"2026-12-25": {"rise": None, "set": "2026-12-25T17:20:00+08:00"}}
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "c.json")
            p.write_text(json.dumps({"days": [{"date": f"2026-12-{22 + i}", "late_min": m, "confirmed": True} for i, m in enumerate(mins)]}), encoding="utf8")
            return v3.calibration(p, sun, date(2026, 12, 24))

    def test_next_dark_rounds_to_minute(self):
        r = self.next_dark((8.35, 12.16, 5.32))                 # 17:28:36.6
        self.assertEqual((r["avg"], r["next_dark"][11:16]), (8.61, "17:29"))
        self.assertEqual(self.next_dark((8.4, 8.4, 8.4))["next_dark"][11:16], "17:28")   # 17:28:24 不進位


if __name__ == "__main__":
    unittest.main()
