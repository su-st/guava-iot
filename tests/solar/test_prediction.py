
"""R5 預測及 S1 候選時間測試，使用模擬條件。"""

import unittest
from datetime import datetime

from sunset.calibration import (
    TrainingResult,
    predict_calibration
)


class TestPrediction(unittest.TestCase):

    def setUp(self):
        self.training = TrainingResult(
            training_dates=[
                "2026-12-19",
                "2026-12-20",
                "2026-12-21"
            ],
            offset_min=-5.0,
            excluded=[]
        )

        self.target_day = {
            "date": "2026-12-22",
            "calc_valid": True,
            "calc_sunset": "2026-12-22T17:16:00+08:00",
            "cwa_valid": True,
            "cwa_sunset": "2026-12-22T17:22:00+08:00"
        }

        self.frozen_at = datetime.fromisoformat(
            "2026-12-22T10:00:00+08:00"
        )

        # 僅供模擬測試的截止條件
        self.cutoff = datetime.fromisoformat(
            "2026-12-23T06:31:00+08:00"
        )

    def predict(self, source="FIELD"):
        return predict_calibration(
            self.training,
            target_day=self.target_day,
            normal_source=source,
            frozen_at=self.frozen_at,
            dark_s=120,
            cutoff=self.cutoff,
            cal_version="sim-r5-v1"
        )

    def assert_invalid(self, result, reason):
        self.assertFalse(result["valid"])
        self.assertIsNone(result["offset_min"])
        self.assertIsNone(result["predicted_dark"])
        self.assertIsNone(result["predicted_ready"])
        self.assertIsNone(result["s1_ready"])
        self.assertIsNotNone(reason)

    def test_field_prediction(self):
        result, reason = self.predict()

        self.assertTrue(result["valid"])
        self.assertEqual(result["offset_min"], -5.0)

        self.assertEqual(
            result["predicted_dark"],
            "2026-12-22T17:17:00+08:00"
        )

        self.assertEqual(
            result["predicted_ready"],
            "2026-12-22T17:19:00+08:00"
        )

        self.assertEqual(
            result["s1_ready"],
            "2026-12-22T17:22:00+08:00"
        )

        self.assertIsNone(reason)

    def test_cwa_prediction(self):
        result, reason = self.predict("CWA")

        self.assertTrue(result["valid"])

        self.assertEqual(
            result["predicted_ready"],
            result["s1_ready"]
        )

        self.assertEqual(result["calibration_source"], "CWA")
        self.assertIsNone(reason)

    def test_insufficient_training(self):
        self.training.training_dates = ["2026-12-21"]
        self.training.offset_min = None

        self.assert_invalid(*self.predict())

    def test_missing_official(self):
        self.target_day["cwa_valid"] = False
        self.target_day["cwa_sunset"] = None

        self.assert_invalid(*self.predict())

    def test_missing_cutoff(self):
        self.cutoff = None

        self.assert_invalid(*self.predict())

    def test_cutoff_reached(self):
        self.cutoff = datetime.fromisoformat(
            "2026-12-22T17:22:00+08:00"
        )

        self.assert_invalid(*self.predict())

    def test_future_training(self):
        self.training.training_dates = [
            "2026-12-20",
            "2026-12-21",
            "2026-12-22"
        ]

        self.assert_invalid(*self.predict())

    def test_unavailable_normal_source(self):
        self.assert_invalid(*self.predict("NONE"))

        self.target_day["calc_valid"] = False
        self.target_day["calc_sunset"] = None

        self.assert_invalid(*self.predict("FIELD"))

    def test_cutoff_timezone(self):
        self.cutoff = datetime.fromisoformat(
            "2026-12-23T06:31:00+00:00"
        )

        self.assert_invalid(*self.predict())


if __name__ == "__main__":
    unittest.main()
