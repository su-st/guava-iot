
"""R5 完整排程與 MQTT 契約整合測試。"""

import unittest
from datetime import datetime, timedelta

from sunset.daily import DEFAULT_FIXTURE, build_schedule
from sunset.calibration import load_observations


def make_observation(day, offset):
    sunset = datetime.fromisoformat(
        f"{day}T17:22:00+08:00"
    )

    dark_start = sunset + timedelta(minutes=offset)

    return {
        "data_source": "simulation",
        "site_id": "sim-site",
        "session_id": "sim1",
        "config_version": "sim-c1",
        "calibration_source": "CWA",
        "date": day,
        "sunset_ref": sunset.isoformat(),
        "dark_start": dark_start.isoformat(),
        "dark_confirmed": (
            dark_start + timedelta(minutes=2)
        ).isoformat(),
        "valid": "true",
        "exclude_reason": ""
    }


class TestR5Schedule(unittest.TestCase):

    def setUp(self):
        self.site = {
            "site_id": "sim-site",
            "confirmed": True,
            "latitude": 23.0,
            "longitude": 121.0,
            "timezone": "Asia/Taipei"
        }

        self.records = [
            {
                "Date": day,
                "SunRiseTime": "06:31",
                "SunSetTime": "17:22"
            }
            for day in [
                "2026-12-21",
                "2026-12-22",
                "2026-12-23"
            ]
        ]

        self.payload = {
            "success": "true",
            "records": {
                "locations": {
                    "location": [
                        {
                            "CountyName": "屏東縣",
                            "time": self.records
                        }
                    ]
                }
            }
        }

        self.observations = [
            make_observation("2026-12-19", -4),
            make_observation("2026-12-20", -5),
            make_observation("2026-12-21", -6)
        ]

        # 僅為測試條件，不是正式田區設定
        self.cutoff = datetime.fromisoformat(
            "2026-12-23T06:30:00+08:00"
        )

    def build(self):
        return build_schedule(
            DEFAULT_FIXTURE,
            self.site,
            self.payload,
            self.observations,
            session_id="sim1",
            cutoff=self.cutoff
        )

    def test_valid_prediction_packet(self):
        message, _ = self.build()
        result = message["calibration"]

        self.assertTrue(result["valid"])
        self.assertEqual(result["n"], 3)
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

        self.assertEqual(result["normal_source"], "FIELD")
        self.assertEqual(result["calibration_source"], "CWA")

    def test_original_calibration_csv(self):
        self.observations = load_observations(
            "data/simulated/calibration.csv"
        )

        message, _ = self.build()
        result = message["calibration"]

        self.assertEqual(result["n"], 1)
        self.assertFalse(result["valid"])
        self.assertIsNone(result["predicted_dark"])

    def test_missing_cutoff(self):
        self.cutoff = None

        message, reasons = self.build()

        self.assertFalse(message["calibration"]["valid"])
        self.assertIsNotNone(reasons[-1]["reason"])

    def test_cutoff_after_sunrise(self):
        self.cutoff = datetime.fromisoformat(
            "2026-12-23T07:00:00+08:00"
        )

        message, reasons = self.build()

        self.assertFalse(message["calibration"]["valid"])
        self.assertIsNotNone(reasons[-1]["reason"])

    def test_incomplete_official_night(self):
        self.records.pop()

        message, reasons = self.build()

        self.assertFalse(message["calibration"]["valid"])
        self.assertIsNone(message["calibration"]["s1_ready"])
        self.assertIsNotNone(reasons[-1]["reason"])

    def test_reject_future_observation(self):
        self.observations.append(
            make_observation("2026-12-22", 100)
        )

        message, reasons = self.build()

        self.assertTrue(message["calibration"]["valid"])
        self.assertEqual(message["calibration"]["n"], 3)
        self.assertEqual(message["calibration"]["offset_min"], -5.0)

        self.assertEqual(
            len(reasons[-1]["excluded"]),
            1
        )

    def test_mismatched_session(self):
        self.observations[0]["session_id"] = "other-session"

        message, _ = self.build()

        self.assertEqual(message["calibration"]["n"], 2)
        self.assertFalse(message["calibration"]["valid"])


if __name__ == "__main__":
    unittest.main()
