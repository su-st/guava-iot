"""展示站設定與排程反例。只在記憶體產生合成值，不連線。"""
import copy
from datetime import datetime
import unittest

from contracts.v1.validate import encode
from tests.demo import fixture
from tools import demo_station as t

WHEN = datetime.fromisoformat(fixture.NOW)
STAMP = int(WHEN.timestamp())


class DemoConfig(unittest.TestCase):
    def setUp(self):
        self.good = fixture.config(STAMP)
        t.validate(self.good, STAMP)

    def reject(self, path, value):
        bad = copy.deepcopy(self.good)
        node = bad
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = value
        with self.subTest(path=path, value=value), self.assertRaises(ValueError):
            t.validate(bad, STAMP)

    def test_template_is_blocked(self):
        import json
        with self.assertRaises(ValueError):
            t.validate(json.loads(t.TEMPLATE.read_text("utf8")), STAMP)

    def test_rejects(self):
        for key, values in dict(supervised=[False, 1], low_voltage_led_only=[False], relay_gpio=[18, 25.0],
                relay_contact=["NC", ""], relay_coil_v=[12, 5.0], relay_active_low=[None, 0, True],
                relay_in_idle_mv=[None, 801, 3300, 5000], external_off_resistor=[False], boot_trials=[19],
                boot_glitches=[None, 1], max_on_s=[0, 1801], manual_on=[None], soil_probe=[""],
                dark_s=[9], bright_s=[0], suspect_s=[1, 6], sunrise_margin_s=[-1], extra=[1]).items():
            for v in values:
                self.reject(["demo", key], v)
        for key, values in dict(disconnected_max=[None, 211], bright_raw=[3150], dark_raw=[4095], valid_max=[3999, 4096]).items():
            for v in values:
                self.reject(["demo", "ambient", key], v)
        for key, values in dict(shielded=[False], disconnected_max=[None, 761], on_max=[2301], off_max=[4095],
                                samples=[1, 21], settle_ms=[99, 4500], max_gap_ms=[200]).items():
            for v in values:
                self.reject(["demo", "lamp", key], v)
        for key, values in dict(approved_config=["station-x", "sim-x"], clock_ttl=[10800], isolated=[False],
                                feedback_timeout=[11, 600], max_jump=[0, 1, 11], ttl=[29], lease=[599], source=["simulation"], broker=["mqtt://192.168.1.2:1883"]).items():
            for v in values:
                self.reject(["station", key], v)

    def test_relay_polarity(self):
        import json
        relay = json.loads(t.TEMPLATE.read_text("utf8"))["demo"]
        self.assertIs(relay["relay_active_low"], False)
        self.assertEqual(relay["relay_in_idle_mv"], 0)     # A 12/22 指針電表約 0 V，12/23 複量
        self.assertIn("d.relayActiveLow=false;", t.header(self.good))
        # 跳帽在 L 時的典型組合，兩欄各自都要擋。
        self.good["demo"].update(relay_active_low=True)
        for v in (0, 100, 2000, 3200, 3300):
            self.reject(["demo", "relay_in_idle_mv"], v)

    def test_default_feedback_timeout(self):
        import json
        self.assertEqual(json.loads(t.TEMPLATE.read_text("utf8"))["station"]["feedback_timeout"], 5)

    def test_manual_gate(self):
        self.assertIn("d.manualOn=false; d.manualMaxS=0;", t.header(self.good))
        self.reject(["demo", "manual_on"], True)                 # 第一階段未通過
        self.good["demo"].update(phase1_passed=True, manual_on=True, manual_max_s=120)
        t.validate(self.good, STAMP)
        self.assertIn("d.manualOn=true; d.manualMaxS=120;", t.header(self.good))
        self.reject(["demo", "phase1_passed"], False)
        for v in (0, 29, 591, 901, 60.0, None):                  # 上限 600 秒，須先到期再談鎖定
            self.reject(["demo", "manual_max_s"], v)

    def test_header_has_no_plain_secret(self):
        text = t.header(self.good)
        for k in ("wifi_pass", "password", "ssid"):
            self.assertNotIn(self.good["station"][k], text)
        self.assertIn("d.gate.maxOnMs=600*1000LL", text)

    def test_schedule(self):
        good = fixture.schedule(self.good["demo"])
        start, stop = t.schedule(self.good, encode(good), WHEN)
        self.assertEqual((start.isoformat(), stop.isoformat()),
                         ("2026-12-22T17:19:00+08:00", "2026-12-23T06:05:00+08:00"))
        def bad(change, now=WHEN):
            m = copy.deepcopy(good)
            change(m)
            with self.assertRaises(ValueError):
                t.schedule(self.good, encode(m), now)
        bad(lambda m: m["threshold"].update(valid_min=0))          # 拔線會被當成正常讀值
        bad(lambda m: m["threshold"].update(direction="BRIGHTER_HIGH"))
        bad(lambda m: m.update(config_version="demo-other"))
        bad(lambda m: m.update(boot_id="other-host"))
        bad(lambda m: m.update(data_source="simulation"))
        bad(lambda m: m["days"][2].update(cwa_valid=False, cwa_sunrise=None, cwa_sunset=None, cwa_source=None))
        bad(lambda m: None, datetime.fromisoformat("2026-12-23T12:00:00+08:00"))  # 昨日的排程


if __name__ == "__main__":
    unittest.main()
