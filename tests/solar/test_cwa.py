
"""中央氣象署資料解析測試，全部使用模擬資料。"""

import unittest
from datetime import date
from sunset.cwa import parse_cwa_day


def make_payload():
    """建立模擬 API 回應，不代表實際官方資料。"""

    return {
        "success": "true",
        "records": {
            "locations": {
                "location": [
                    {
                        "CountyName": "高雄市",
                        "time": [
                            {
                                "Date": "2026-12-22",
                                "SunRiseTime": "06:30",
                                "SunSetTime": "17:23"
                            }
                        ]
                    },
                    {
                        "CountyName": "屏東縣",
                        "time": [
                            {
                                "Date": "2026-12-21",
                                "SunRiseTime": "06:30",
                                "SunSetTime": "17:21"
                            },
                            {
                                "Date": "2026-12-22",
                                "SunRiseTime": "06:31",
                                "SunSetTime": "17:22"
                            }
                        ]
                    }
                ]
            }
        }
    }


def pingtung_records(payload):
    return payload["records"]["locations"]["location"][1]["time"]


class TestCwa(unittest.TestCase):

    def setUp(self):
        self.payload = make_payload()
        self.day = date(2026, 12, 22)

    def assert_invalid(self, result):
        self.assertFalse(result.valid)
        self.assertIsNone(result.sunrise)
        self.assertIsNone(result.sunset)
        self.assertIsNotNone(result.reason)

    def test_valid(self):
        result = parse_cwa_day(self.payload, self.day)

        self.assertTrue(result.valid)
        self.assertEqual(
            result.sunrise.isoformat(),
            "2026-12-22T06:31:00+08:00"
        )
        self.assertEqual(
            result.sunset.isoformat(),
            "2026-12-22T17:22:00+08:00"
        )

    def test_missing_county_or_date(self):
        result = parse_cwa_day(
            self.payload, self.day, "臺北市"
        )
        self.assert_invalid(result)

        result = parse_cwa_day(
            self.payload, date(2026, 12, 24)
        )
        self.assert_invalid(result)

    def test_missing_time(self):
        del pingtung_records(self.payload)[1]["SunSetTime"]

        self.assert_invalid(
            parse_cwa_day(self.payload, self.day)
        )

    def test_invalid_time(self):
        pingtung_records(self.payload)[1]["SunRiseTime"] = "25:99"

        self.assert_invalid(
            parse_cwa_day(self.payload, self.day)
        )

    def test_invalid_order(self):
        pingtung_records(self.payload)[1]["SunSetTime"] = "05:00"

        self.assert_invalid(
            parse_cwa_day(self.payload, self.day)
        )

    def test_duplicate_date(self):
        records = pingtung_records(self.payload)
        records.append(records[1].copy())

        self.assert_invalid(
            parse_cwa_day(self.payload, self.day)
        )

    def test_failed_response(self):
        self.payload["success"] = "false"

        self.assert_invalid(
            parse_cwa_day(self.payload, self.day)
        )

    def test_invalid_structure(self):
        self.assert_invalid(
            parse_cwa_day({"success": "true"}, self.day)
        )

    def test_duplicate_county(self):
        locations = self.payload["records"]["locations"]["location"]
        locations.append(locations[1].copy())

        self.assert_invalid(
            parse_cwa_day(self.payload, self.day)
        )


if __name__ == "__main__":
    unittest.main()
