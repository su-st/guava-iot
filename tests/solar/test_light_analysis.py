"""BRIGHTER_LOW 光照分析的合成資料測試。"""

import unittest

from sunset.light_analysis import summarize, fit_lux_models


def sample(raw, lux, session):
    return {
        "data_source": "simulation",
        "sensor_id": "simA",
        "session_id": session,
        "ambient_raw": raw,
        "reference_lux": lux,
        "reference_type": "sim-reference",
        "reference_device": "sim-meter",
        "supply_voltage": "3.3",
        "location": "sim-site"
    }


class TestLightAnalysis(unittest.TestCase):

    def setUp(self):
        self.rows = [
            sample(1000, 60, "train"),
            sample(2000, 40, "train"),
            sample(3000, 20, "train"),
            sample(1500, 50, "validation"),
            sample(2500, 30, "validation")
        ]

    def fit(self, rows=None):
        return fit_lux_models(
            self.rows if rows is None else rows,
            "simA",
            "sim-meter",
            ["train"],
            ["validation"]
        )

    def test_preserve_raw_adc(self):
        result = summarize([sample(1800, "", "test")])[0]

        self.assertEqual(result["direction"], "BRIGHTER_LOW")
        self.assertEqual(result["adc_mean"], 1800)
        self.assertEqual(result["reference_count"], 0)

    def test_missing_reference(self):
        result = self.fit([
            sample(1800, "", "train")
        ])

        self.assertFalse(result["available"])

    def test_independent_validation(self):
        result = self.fit()

        self.assertTrue(result["available"], result["reason"])
        self.assertFalse(result["formal_verified"])
        self.assertLess(result["linear"]["slope"], 0)
        self.assertLess(result["nonlinear"]["slope"], 0)
        self.assertAlmostEqual(result["linear"]["MAE"], 0)
        self.assertEqual(result["linear"]["n"], 2)

    def test_overlapping_sessions(self):
        result = fit_lux_models(
            self.rows,
            "simA",
            "sim-meter",
            ["train"],
            ["train"]
        )

        self.assertFalse(result["available"])

    def test_wrong_direction(self):
        rows = [
            sample(1000, 20, "train"),
            sample(2000, 40, "train"),
            sample(3000, 60, "train"),
            sample(1500, 30, "validation")
        ]

        self.assertFalse(self.fit(rows)["available"])

    def test_outside_range(self):
        rows = self.rows[:3] + [
            sample(3500, 10, "validation")
        ]

        self.assertFalse(self.fit(rows)["available"])

    def test_mixed_sources(self):
        self.rows[-1]["data_source"] = "measured"

        self.assertFalse(self.fit()["available"])


if __name__ == "__main__":
    unittest.main()