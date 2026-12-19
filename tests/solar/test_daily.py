
"""每日排程整合測試，所有資料均為模擬。"""

import unittest

from sunset.daily import (
    DEFAULT_FIXTURE,
    build_schedule,
    calculate
)


class TestDaily(unittest.TestCase):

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

    def build(self):
        return build_schedule(
            DEFAULT_FIXTURE,
            self.site,
            self.payload,
            []
        )

    def test_three_day_schedule(self):
        message = calculate(
            self.site,
            self.payload,
            []
        )

        self.assertEqual(message["schema_version"], "1.1")
        self.assertEqual(message["data_source"], "simulation")

        self.assertEqual(
            [day["date"] for day in message["days"]],
            ["2026-12-21", "2026-12-22", "2026-12-23"]
        )

        today = message["days"][1]

        self.assertEqual(
            today["calc_sunrise"],
            "2026-12-22T06:33:00+08:00"
        )

        self.assertEqual(today["rise_diff_min"], 2)
        self.assertEqual(today["set_diff_min"], -6)

        self.assertEqual(
            message["calibration"]["normal_source"],
            "FIELD"
        )

        self.assertFalse(message["calibration"]["valid"])
        self.assertEqual(message["calibration"]["n"], 0)

    def test_official_missing(self):
        self.payload["success"] = "false"

        message, reasons = self.build()

        for day in message["days"]:
            self.assertTrue(day["calc_valid"])
            self.assertFalse(day["cwa_valid"])
            self.assertIsNone(day["rise_diff_min"])
            self.assertIsNone(day["set_diff_min"])

        self.assertEqual(
            message["calibration"]["normal_source"],
            "FIELD"
        )

        self.assertIsNotNone(reasons[1]["cwa_reason"])

    def test_official_fallback(self):
        self.site["confirmed"] = False

        message, _ = self.build()

        self.assertEqual(
            message["calibration"]["normal_source"],
            "CWA"
        )

        for day in message["days"]:
            self.assertFalse(day["calc_valid"])
            self.assertTrue(day["cwa_valid"])

    def test_missing_tomorrow(self):
        self.site["confirmed"] = False
        self.records.pop()

        message, _ = self.build()

        self.assertFalse(message["days"][2]["cwa_valid"])

        self.assertEqual(
            message["calibration"]["normal_source"],
            "NONE"
        )

    def test_both_sources_missing(self):
        self.site["confirmed"] = False
        self.payload["success"] = "false"

        message, _ = self.build()

        self.assertEqual(
            message["calibration"]["normal_source"],
            "NONE"
        )

        self.assertFalse(message["calibration"]["valid"])

    def test_wrong_site(self):
        self.site["site_id"] = "wrong-site"

        with self.assertRaises(ValueError):
            self.build()

    def test_observations_not_ignored(self):
        with self.assertRaises(NotImplementedError):
            calculate(
                self.site,
                self.payload,
                [{"date": "2026-12-21"}]
            )


if __name__ == "__main__":
    unittest.main()
