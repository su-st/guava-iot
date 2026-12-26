"""合成資料測試（不是真實排程，不發布 MQTT、不接設備）。"""

import json
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from contracts.v1.validate import Receiver, SIM, encode, time
from sunset.daily import DEFAULT_FIXTURE, build_schedule, main
from sunset.integration_demo import demo_schedule


class TestMeasuredSchedule(unittest.TestCase):
    def setUp(self):
        self.day = date(2026, 12, 23)
        self.now = datetime.fromisoformat("2026-12-23T16:01:09.5+08:00")
        self.config = {
            "device_id": "test-only-device", "site_id": "test-only-site",
            "host_boot": "test-only-host", "county": "測試縣",
            "config_version": "demo-test-only", "seq": 10,
            "schedule_version": 11,
            "on_below": 1000, "off_above": 2000,
            "valid_min": 1, "valid_max": 3999
        }
        self.rows = [
            {"Date": (self.day + timedelta(days=i)).isoformat(),
             "SunRiseTime": "06:31", "SunSetTime": "17:22"}
            for i in (-1, 0, 1)
        ]
        self.payload = {
            "success": "true",
            "result": {"resource_id": "A-B0062-001"},
            "records": {"locations": {"location": [
                {"CountyName": "測試縣", "time": self.rows}
            ]}}
        }

    def build(self, **kwargs):
        params = {"measured_config": self.config,
                  "target_date": self.day, "now": self.now}
        params.update(kwargs)
        return build_schedule(None, None, self.payload, [], **params)

    def test_complete_contract(self):
        m, reasons = self.build()
        self.assertEqual(m["data_source"], "measured")
        self.assertEqual(m["source"], "CWA")
        self.assertEqual(m["boot_id"], "test-only-host")
        self.assertEqual(m["site_id"], "test-only-site")
        self.assertEqual(m["seq"], 10)
        self.assertEqual(m["schedule_version"], 11)
        self.assertEqual(m["config_version"], "demo-test-only")
        self.assertEqual(m["timestamp"], "2026-12-23T16:01:09+08:00")
        self.assertEqual(m["updated_at"], m["timestamp"])
        self.assertLessEqual(time(m["timestamp"]), self.now)
        self.assertEqual(m["valid_until"], "2026-12-24T06:31:00+08:00")
        self.assertEqual([d["date"] for d in m["days"]],
                         ["2026-12-22", "2026-12-23", "2026-12-24"])
        for d in m["days"]:
            self.assertTrue(d["cwa_valid"])
            self.assertFalse(d["calc_valid"])
            self.assertIsNone(d["calc_sunrise"])
            self.assertIsNone(d["rise_diff_min"])
            self.assertEqual(d["cwa_source"], "A-B0062-001")
        self.assertEqual(m["threshold"]["direction"], "BRIGHTER_LOW")
        self.assertEqual(m["threshold"]["unit"], "ADC")
        self.assertEqual(m["threshold"]["version"], self.config["config_version"])
        for k in ("on_below", "off_above", "valid_min", "valid_max"):
            self.assertEqual(m["threshold"][k], self.config[k])
        self.assertFalse(m["calibration"]["valid"])
        self.assertEqual(m["calibration"]["n"], 0)
        self.assertEqual(m["calibration"]["normal_source"], "CWA")
        self.assertIsNone(m["calibration"]["s1_ready"])
        self.assertIsNone(m["lux_model_version"])
        self.assertEqual(len(reasons), 4)

    def test_all_three_days_required(self):
        for i in range(3):
            with self.subTest(missing=i):
                row = self.rows.pop(i)
                with self.assertRaises(ValueError):
                    self.build()
                self.rows.insert(i, row)

    def test_duplicate_cwa_day(self):
        self.rows.append(self.rows[1].copy())
        with self.assertRaises(ValueError):
            self.build()

    def test_wrong_county(self):
        self.config["county"] = "錯誤縣"
        with self.assertRaises(ValueError):
            self.build()

    def test_invalid_cwa_time(self):
        self.rows[1]["SunSetTime"] = "25:00"
        with self.assertRaises(ValueError):
            self.build()

    def test_wrong_dataset(self):
        self.payload["result"]["resource_id"] = "OTHER"
        with self.assertRaises(ValueError):
            self.build()

    def test_cwa_failure(self):
        self.payload["success"] = False
        with self.assertRaises(ValueError):
            self.build()

    def test_threshold_rejected(self):
        for key, invalid in [
            ("valid_min", 0), ("valid_min", 1001),
            ("on_below", 2000), ("off_above", 4000),
            ("valid_max", 4096), ("valid_max", True),
            ("on_below", 1000.5), ("off_above", None),
            ("valid_min", -1)
        ]:
            with self.subTest(key=key, invalid=invalid):
                old = self.config[key]
                self.config[key] = invalid
                with self.assertRaises(ValueError):
                    self.build()
                self.config[key] = old

    def test_requires_approved_values(self):
        for key in ("device_id", "site_id", "host_boot", "county",
                    "config_version", "seq", "schedule_version"):
            with self.subTest(key=key):
                old = self.config.pop(key)
                with self.assertRaises(ValueError):
                    self.build()
                self.config[key] = old

    def test_no_simulation_config_version(self):
        self.config["config_version"] = "sim-c1"
        with self.assertRaises(ValueError):
            self.build()

    def test_no_future_or_past_target(self):
        for offset in (-1, 1):
            with self.assertRaises(ValueError):
                self.build(target_date=self.day + timedelta(days=offset))

    def test_wrong_clock_zone(self):
        for wrong in (self.now.replace(tzinfo=None),
                      self.now.astimezone(timezone.utc)):
            with self.assertRaises(ValueError):
                self.build(now=wrong)

    def test_expiration_limit(self):
        for value in ("2026-12-24T06:30:59+08:00",
                      "2026-12-24T17:22:01+08:00"):
            self.config["valid_until"] = value
            with self.assertRaises(ValueError):
                self.build()
        self.config["valid_until"] = "2026-12-24T12:00:00+08:00"
        self.assertEqual(self.build()[0]["valid_until"], self.config["valid_until"])

    def test_no_simulation_template(self):
        with self.assertRaises(ValueError):
            build_schedule(DEFAULT_FIXTURE, None, self.payload, [],
                           measured_config=self.config, target_date=self.day,
                           now=self.now)

    def test_no_unverified_calibration(self):
        with self.assertRaises(ValueError):
            build_schedule(None, None, self.payload, [{"date": "2026-12-22"}],
                           measured_config=self.config, target_date=self.day,
                           now=self.now)

    def test_sim_receiver_still_rejects_measured(self):
        m, _ = self.build()
        receiver = Receiver()
        with self.assertRaises(ValueError):
            receiver.accept(encode(m), receiver.topic("schedule"), time(SIM["now"]))

    def test_known_simulation_unchanged(self):
        m, _ = demo_schedule()
        self.assertEqual(m["data_source"], "simulation")
        self.assertEqual(m["calibration"]["offset_min"], -5.0)
        self.assertTrue(m["calibration"]["valid"])
        example = Path("sunset/examples/schedule.simulation.json")
        self.assertEqual(json.loads(example.read_bytes()), m)

    def test_cli_validates_before_writing_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            cfg, cwa, dest = [root / name for name in ("cfg.json", "cwa.json", "out.json")]
            cwa.write_text(json.dumps(self.payload), encoding="utf-8")
            argv = ["daily", "--measured-config", str(cfg), "--date",
                    self.day.isoformat(), "--cwa-file", str(cwa), "--output", str(dest)]

            # CLI still calls the real builder; only the test clock is frozen.
            with patch.object(sys, "argv", argv), patch(
                "sunset.daily.build_schedule",
                side_effect=lambda *a, **kw: build_schedule(*a, **kw, now=self.now)
            ), patch("sys.stdout"), patch("sys.stderr"):
                cfg.write_text(json.dumps({**self.config, "valid_min": 0}), encoding="utf-8")
                with self.assertRaises(SystemExit):
                    main()
                self.assertFalse(dest.exists())
                cfg.write_text(json.dumps(self.config), encoding="utf-8")
                main()
                raw = dest.read_bytes()
                self.assertEqual(json.loads(raw), self.build()[0])
                with self.assertRaises(SystemExit):
                    main()
                self.assertEqual(dest.read_bytes(), raw)


if __name__ == "__main__":
    unittest.main()
