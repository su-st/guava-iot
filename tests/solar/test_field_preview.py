"""實際場域日照預覽測試，使用合成資料。"""

import unittest
from datetime import date

from sunset.field_preview import build_preview


class TestFieldPreview(unittest.TestCase):

    def setUp(self):
        self.target = date(2026, 12, 22)

        self.site = {
            "confirmed": False,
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
        return build_preview(
            self.target,
            self.site,
            self.payload,
            "屏東縣"
        )

    def test_unconfirmed_site(self):
        result = self.build()

        self.assertFalse(result["site_confirmed"])
        self.assertEqual(
            result["normal_source_candidate"], "CWA"
        )
        self.assertEqual(len(result["days"]), 3)

        for day in result["days"]:
            self.assertIsNone(day["calc_sunset"])
            self.assertFalse(day["calc_valid"])
            self.assertTrue(day["cwa_valid"])

    def test_confirmed_site(self):
        self.site.update({
            "confirmed": True,
            "latitude": 23.0,
            "longitude": 121.0
        })

        result = self.build()

        self.assertEqual(
            result["normal_source_candidate"], "FIELD"
        )

        for day in result["days"]:
            self.assertTrue(day["calc_valid"])

    def test_incomplete_official_schedule(self):
        self.records.pop()
        result = self.build()

        self.assertEqual(
            result["normal_source_candidate"], "NONE"
        )

    def test_preview_is_not_mqtt_schedule(self):
        result = self.build()

        self.assertEqual(
            result["kind"], "field_schedule_preview"
        )
        self.assertNotIn("schema_version", result)


if __name__ == "__main__":
    unittest.main()