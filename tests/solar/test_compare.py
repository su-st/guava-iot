
"""日照比對測試，使用模擬座標及模擬官方資料。"""

import unittest
from datetime import date

from sunset.compare import compare_day


class TestCompare(unittest.TestCase):

    def setUp(self):
        self.day = date(2026, 12, 22)

        self.site = {
            "confirmed": True,
            "latitude": 23.0,
            "longitude": 121.0,
            "timezone": "Asia/Taipei"
        }

        self.record = {
            "Date": "2026-12-22",
            "SunRiseTime": "06:31",
            "SunSetTime": "17:22"
        }

        self.payload = {
            "success": "true",
            "records": {
                "locations": {
                    "location": [
                        {
                            "CountyName": "屏東縣",
                            "time": [self.record]
                        }
                    ]
                }
            }
        }

    def compare(self):
        return compare_day(
            self.day,
            self.site,
            self.payload
        )

    def test_signed_difference(self):
        fields, reasons = self.compare()

        self.assertTrue(fields["calc_valid"])
        self.assertTrue(fields["cwa_valid"])

        self.assertEqual(fields["rise_diff_min"], 2)
        self.assertEqual(fields["set_diff_min"], -6)

        self.assertEqual(fields["calc_source"], "FIELD")
        self.assertEqual(fields["cwa_source"], "A-B0062-001")

        self.assertIsNone(reasons["calc_reason"])
        self.assertIsNone(reasons["cwa_reason"])

    def test_zero_difference(self):
        self.record["SunRiseTime"] = "06:33"
        self.record["SunSetTime"] = "17:16"

        fields, _ = self.compare()

        self.assertEqual(fields["rise_diff_min"], 0)
        self.assertEqual(fields["set_diff_min"], 0)

    def test_missing_official(self):
        self.payload["success"] = "false"

        fields, reasons = self.compare()

        self.assertTrue(fields["calc_valid"])
        self.assertFalse(fields["cwa_valid"])

        self.assertIsNone(fields["cwa_sunrise"])
        self.assertIsNone(fields["cwa_sunset"])
        self.assertIsNone(fields["cwa_source"])

        self.assertIsNone(fields["rise_diff_min"])
        self.assertIsNone(fields["set_diff_min"])
        self.assertIsNotNone(reasons["cwa_reason"])

    def test_unconfirmed_site(self):
        self.site["confirmed"] = False

        fields, reasons = self.compare()

        self.assertFalse(fields["calc_valid"])
        self.assertTrue(fields["cwa_valid"])

        self.assertIsNone(fields["calc_sunrise"])
        self.assertIsNone(fields["calc_sunset"])
        self.assertIsNone(fields["calc_source"])

        self.assertIsNone(fields["rise_diff_min"])
        self.assertIsNone(fields["set_diff_min"])
        self.assertIsNotNone(reasons["calc_reason"])

    def test_invalid_coordinates(self):
        self.site["latitude"] = 100.0

        fields, reasons = self.compare()

        self.assertFalse(fields["calc_valid"])
        self.assertTrue(fields["cwa_valid"])
        self.assertIsNone(fields["rise_diff_min"])
        self.assertIsNone(fields["set_diff_min"])
        self.assertIsNotNone(reasons["calc_reason"])

    def test_wrong_timezone(self):
        self.site["timezone"] = "UTC"

        fields, _ = self.compare()

        self.assertFalse(fields["calc_valid"])
        self.assertTrue(fields["cwa_valid"])
        self.assertIsNone(fields["rise_diff_min"])

    def test_both_invalid(self):
        self.site["confirmed"] = False
        self.payload["success"] = "false"

        fields, reasons = self.compare()

        self.assertFalse(fields["calc_valid"])
        self.assertFalse(fields["cwa_valid"])

        self.assertIsNone(fields["calc_source"])
        self.assertIsNone(fields["cwa_source"])
        self.assertIsNone(fields["rise_diff_min"])
        self.assertIsNone(fields["set_diff_min"])

        self.assertIsNotNone(reasons["calc_reason"])
        self.assertIsNotNone(reasons["cwa_reason"])


if __name__ == "__main__":
    unittest.main()
