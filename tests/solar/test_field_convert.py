"""Synthetic FIELD samples only; never label the fixtures as field evidence."""
import unittest
from datetime import datetime, timedelta

from sunset.field_convert import convert, FIELDS


class TestFieldConvert(unittest.TestCase):
    def setUp(self):
        self.start = datetime.fromisoformat("2026-12-22T16:00:00+08:00")
        self.cfg = {
            "date": "2026-12-22", "site_id": "test-only",
            "session_id": "test-only", "config_version": "test-only",
            "device_id": "esp01", "firmware_version": "test-only",
            "notes": "synthetic test conditions", "normal_source": "CWA",
            "sunset_ref": "2026-12-22T17:19:00+08:00",
            "window_start": self.start.isoformat(),
            "window_end": (self.start+timedelta(hours=3)).isoformat(),
            "dark_adc": 2000, "dark_compare": "ge", "dark_s": 10,
            "max_gap_s": 6, "max_age_ms": 1000,
            "natural_off_verified": True,
        }

    def frame(self, t, value, *, sample=None, health="VALID", boot="test-boot",
              command="OFF", feedback="UNKNOWN", utc=None):
        ms = t*1000+10000
        if sample is None:
            sample = ms
        if utc is None:
            utc = int(self.start.timestamp())+t
        return ",".join(map(str, [
            "FIELD", "measured", "esp01", boot, ms, utc, 1, 0, 1,
            command, feedback, "INVALID", health, sample, value,
            "VALID", ms, 1800, "VALID", ms, 2000,
            "VALID", ms, 25.0, "VALID", ms, 70.0
        ]))

    def normal(self):
        return [self.frame(t, v) for t, v in [(0, 1800), (5, 2000), (10, 2200), (15, 2300)]]

    def test_bright_to_dark(self):
        r, d = convert(self.normal(), self.cfg)
        self.assertEqual(tuple(r), FIELDS)
        self.assertEqual(r["valid"], "true")
        self.assertEqual(r["dark_start"], "2026-12-22T16:00:05+08:00")
        self.assertEqual(r["dark_confirmed"], "2026-12-22T16:00:15+08:00")
        self.assertAlmostEqual(float(r["offset_min"]), -4735/60)
        for name in ("normal_ready", "command_at", "feedback_at", "target_date", "cal_version"):
            self.assertEqual(r[name], "")
        self.assertEqual(d["unique_samples"], 4)

    def assert_invalid(self, lines, reason):
        r, _ = convert(lines, self.cfg)
        self.assertEqual(r["valid"], "false")
        self.assertIn(reason, r["exclude_reason"])
        self.assertEqual(r["dark_start"], "")
        self.assertEqual(r["dark_confirmed"], "")
        self.assertEqual(r["offset_min"], "")

    def test_unverified_off(self):
        self.cfg["natural_off_verified"] = False
        self.assert_invalid(self.normal(), "not independently verified")

    def test_duplicate_no_extra_duration(self):
        lines = self.normal()
        lines.insert(2, self.frame(6, 2000, sample=15000))
        r, d = convert(lines, self.cfg)
        self.assertEqual(r["valid"], "true")
        self.assertEqual(d["duplicate_samples"], 1)
        self.assertEqual(r["dark_confirmed"], "2026-12-22T16:00:15+08:00")

    def test_conflicting_duplicate(self):
        lines = self.normal()
        lines.insert(2, self.frame(6, 2500, sample=15000))
        self.assert_invalid(lines, "conflicting duplicate")

    def test_gap(self):
        self.assert_invalid([self.frame(0, 1800), self.frame(8, 2200),
                             self.frame(13, 2200), self.frame(18, 2200)], "missing or out-of-order")

    def test_already_dark(self):
        self.assert_invalid([self.frame(t, 2200) for t in (0, 5, 10)], "already dark")

    def test_health(self):
        self.assert_invalid([self.frame(0, 1800), self.frame(5, "", health="INVALID")],
                            "invalid ambient ADC")

    def test_early_clock_invalid(self):
        r, d = convert([self.frame(0, 1800, utc=0)]+self.normal(), self.cfg)
        self.assertEqual(r["valid"], "true")
        self.assertEqual(d["unsynced_rows"], 1)

    def test_clock_loss(self):
        self.assert_invalid([self.frame(0, 1800), self.frame(5, 2200, utc=0)],
                            "clock became invalid")

    def test_lamp_on(self):
        self.assert_invalid([self.frame(0, 1800), self.frame(5, 2200, feedback="ON")],
                            "lamp reported ON")

    def test_reboot(self):
        self.assert_invalid([self.frame(0, 1800), self.frame(5, 2200, boot="other")],
                            "rebooted")

    def test_strict_threshold(self):
        self.cfg["dark_compare"] = "gt"
        self.assert_invalid(self.normal(), "no complete continuous")

    def test_short_low_light(self):
        self.assert_invalid([self.frame(t, v) for t, v in
                             [(0, 1800), (5, 2200), (10, 1800), (15, 2300)]],
                            "no complete continuous")

    def test_stale_sample(self):
        self.assert_invalid([self.frame(0, 1800), self.frame(5, 2200, sample=13000)],
                            "stale ambient sample")

    def test_clock_jump(self):
        self.assert_invalid([self.frame(0, 1800),
                             self.frame(5, 2200, utc=int(self.start.timestamp())+9)],
                            "clock disagree")

    def test_malformed_field(self):
        self.assert_invalid(self.normal()+["FIELD,measured,esp01"], "malformed FIELD")

    def test_wrong_device(self):
        self.assert_invalid([self.normal()[0].replace("esp01", "esp02")],
                            "unexpected device")

    def test_missing_beginning(self):
        self.assert_invalid([self.frame(10, 1800)], "missing samples at beginning")


if __name__ == "__main__":
    unittest.main()
