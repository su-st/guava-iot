"""T14 節能估算：用可手算的樣本驗證時數、失聯、未知、範圍與每日切分。"""
import base64, io, json, os, sqlite3, tempfile, unittest, importlib.util
from contextlib import closing, redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

spec = importlib.util.spec_from_file_location("energy", "node-red/storage/energy.py")
energy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(energy)
SCHEMA = Path("node-red/storage/schema.sql").read_text("utf8")
TPE = energy.TPE
D = datetime(2026, 12, 20, tzinfo=TPE)  # 12/20 晚上到 12/21 早上


def at(h, m=0, day=0):
    return D + timedelta(days=day, hours=h, minutes=m)


def night_samples(skip=(), unknown=()):
    """17:30 起每 30 分一筆到隔天 06:30；18:00–22:30 回饋 ON（亮到 23:00），之後 OFF。"""
    out, t = [], at(17, 30)
    while t <= at(6, 30, day=1):
        fb = "ON" if at(18) <= t < at(23) else "OFF"
        if t in unknown:
            fb = "UNKNOWN"
        if t not in skip:
            out.append((t, fb, "ON" if fb == "ON" else "OFF"))
        t += timedelta(minutes=30)
    return out


def make_db(path, samples):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(SCHEMA)
        for i, (t, fb, cmd) in enumerate(samples):
            body = json.dumps({"data_source": "simulation", "lamp_feedback": fb, "lamp_command": cmd})
            db.execute("INSERT INTO messages(device,boot,kind,seq,occurred,body) VALUES('esp01','sim-01','telemetry',?,?,?)",
                       (i + 1, t.isoformat(), body))


class Energy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "e.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def est(self, samples, now, gap=1800, power=10.0, days=1, end=D.date()):
        make_db(self.db, samples)
        with closing(energy.connect(self.db)) as db:
            return energy.estimate(db, end, days, now, gap, power)

    def test_complete_night(self):
        r = self.est(night_samples(), now=at(12, day=1))
        n = r["nights"][0]
        self.assertEqual((n["confirmed_on_h"], n["confirmed_off_h"], n["unknown_h"], n["lost_h"]), (5, 7, 0, 0))
        self.assertEqual(n["command_on_h"], 5)
        self.assertTrue(n["complete"] and n["comparable"])
        self.assertAlmostEqual(n["saving_kwh"], 10 * (12 - 5) / 1000)  # 0.07 kWh
        self.assertIsNone(n["saving_min_kwh"])

    def test_gap_gives_range_not_value(self):
        # 01:30、02:00、02:30 三筆遺失：01:00 那筆延續 30 分到 01:30，之後到 03:00 失聯 1.5 h
        skip = {at(1, 30, 1), at(2, 0, 1), at(2, 30, 1)}
        n = self.est(night_samples(skip=skip), now=at(12, day=1))["nights"][0]
        self.assertEqual((n["confirmed_on_h"], n["confirmed_off_h"], n["lost_h"]), (5, 5.5, 1.5))
        self.assertFalse(n["comparable"])
        self.assertEqual(n["reason"], "gaps")
        self.assertIsNone(n["saving_kwh"])
        self.assertAlmostEqual(n["saving_min_kwh"], 10 * (12 - 5 - 1.5) / 1000)
        self.assertAlmostEqual(n["saving_max_kwh"], 10 * (12 - 5) / 1000)

    def test_unknown_not_counted_as_off(self):
        n = self.est(night_samples(unknown={at(23, 0)}), now=at(12, day=1))["nights"][0]
        self.assertEqual((n["confirmed_on_h"], n["confirmed_off_h"], n["unknown_h"]), (5, 6.5, 0.5))
        self.assertEqual(n["reason"], "gaps")

    def test_in_progress_and_no_power(self):
        n = self.est(night_samples(), now=at(1, day=1), power=None)["nights"][0]
        self.assertEqual((n["confirmed_on_h"], n["confirmed_off_h"]), (5, 2))
        self.assertEqual((n["complete"], n["reason"], n["saving_kwh"], n["saving_min_kwh"]), (False, "in_progress", None, None))

    def test_no_data_night(self):
        n = self.est([], now=at(12, day=1))["nights"][0]
        self.assertEqual((n["lost_h"], n["reason"], n["saving_kwh"]), (12, "no_data", None))

    def test_stale_prior_sample_not_carried(self):
        # 17:00 的 ON 距 18:00 超過 max_gap，不延續；18:00–18:30 算失聯
        samples = [(at(17), "ON", "ON"), (at(18, 30), "OFF", "OFF")]
        n = self.est(samples, now=at(19), gap=1800)["nights"][0]
        self.assertEqual((n["confirmed_on_h"], n["lost_h"], n["confirmed_off_h"]), (0, 0.5, 0.5))

    def test_daily_split_at_midnight(self):
        r = self.est(night_samples(), now=at(12, day=1), days=2, end=(D + timedelta(days=1)).date())
        days = {d["day"]: d for d in r["days"]}
        self.assertEqual(days["2026-12-20"]["confirmed_on_h"], 5)  # 18:00–23:00 都在 12/20
        self.assertEqual(days["2026-12-21"]["confirmed_on_h"], 0)
        self.assertFalse(days["2026-12-21"]["complete"])
        self.assertEqual([n["night"] for n in r["nights"]], ["2026-12-21", "2026-12-20"])  # 新的在前

    def test_main_power_env_and_bad_params(self):
        make_db(self.db, night_samples())
        q = lambda p: base64.b64encode(json.dumps(p).encode()).decode()
        for env, expect in (({"LAMP_POWER_W": "10"}, 10.0), ({"LAMP_POWER_W": ""}, None), ({"LAMP_POWER_W": "-3"}, None)):
            out = io.StringIO()
            with mock.patch.dict(os.environ, env), redirect_stdout(out):
                code = energy.main(["--db", str(self.db), "--q", q({"end": "2026-12-20", "days": 1}),
                                    "--max-gap-s", "1800"], now=at(12, day=1))
            r = json.loads(out.getvalue())
            self.assertEqual((code, r["power_w"]), (0, expect))
        for p, reason in (({"end": "2026/12/20"}, "end"), ({"end": "2026-12-20", "days": 0}, "days"),
                          ({"end": "2026-12-20", "days": 99}, "days"), ({"end": "2026-12-20", "days": True}, "days")):
            out = io.StringIO()
            with redirect_stdout(out):
                code = energy.main(["--db", str(self.db), "--q", q(p)], now=at(12, day=1))
            self.assertEqual((code, json.loads(out.getvalue())["reason"]), (1, reason))


if __name__ == "__main__":
    unittest.main()
