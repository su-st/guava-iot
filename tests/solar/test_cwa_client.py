
"""氣象署資料取得測試，全程使用 Mock，不連網。"""

import json
import os
import unittest

from datetime import date
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse, parse_qs

from sunset.cwa import parse_cwa_day
from sunset.cwa_client import (
    CwaFetchError,
    MAX_RESPONSE_BYTES,
    NoRedirect,
    fetch_cwa_payload
)


class TestCwaClient(unittest.TestCase):

    def setUp(self):
        self.start = date(2026, 12, 21)
        self.end = date(2026, 12, 23)

        env = patch.dict(
            os.environ,
            {"CWA_API_KEY": "mock-key"},
            clear=True
        )

        env.start()
        self.addCleanup(env.stop)

        network = patch(
            "sunset.cwa_client.build_opener"
        )

        self.build_opener = network.start()
        self.addCleanup(network.stop)

        self.opener = self.build_opener.return_value

        self.response = (
            self.opener.open.return_value
            .__enter__.return_value
        )

        self.payload = {
            "success": "true",
            "records": {
                "locations": {
                    "location": [
                        {
                            "CountyName": "屏東縣",
                            "time": [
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

    def fetch(self):
        return fetch_cwa_payload(
            "屏東縣",
            self.start,
            self.end,
            allow_network=True
        )

    def test_network_disabled_by_default(self):
        with self.assertRaises(CwaFetchError):
            fetch_cwa_payload(
                "屏東縣", self.start, self.end
            )

        self.build_opener.assert_not_called()

    def test_missing_api_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(CwaFetchError):
                self.fetch()

        self.build_opener.assert_not_called()

    def test_invalid_date_range(self):
        with self.assertRaises(ValueError):
            fetch_cwa_payload(
                "屏東縣",
                self.end,
                self.start,
                allow_network=True
            )

        self.build_opener.assert_not_called()

    def test_valid_payload(self):
        self.response.read.return_value = (
            json.dumps(self.payload).encode("utf-8")
        )

        result = self.fetch()

        self.assertEqual(result, self.payload)

        day = parse_cwa_day(
            result,
            date(2026, 12, 22),
            "屏東縣"
        )

        self.assertTrue(day.valid)

        request = self.opener.open.call_args.args[0]
        query = parse_qs(
            urlparse(request.full_url).query
        )

        self.assertEqual(
            request.get_header("Authorization"),
            "mock-key"
        )

        self.assertNotIn("mock-key", request.full_url)
        self.assertEqual(query["CountyName"], ["屏東縣"])
        self.assertEqual(query["timeFrom"], ["2026-12-21"])
        self.assertEqual(query["timeTo"], ["2026-12-23"])

        self.assertEqual(
            self.opener.open.call_args.kwargs["timeout"],
            10
        )

    def test_http_error(self):
        self.opener.open.side_effect = HTTPError(
            "https://example.invalid",
            401,
            "mock-key",
            None,
            None
        )

        with self.assertRaises(CwaFetchError) as error:
            self.fetch()

        self.assertIn("401", str(error.exception))
        self.assertNotIn("mock-key", str(error.exception))

    def test_connection_error(self):
        self.opener.open.side_effect = URLError(
            "mock-key"
        )

        with self.assertRaises(CwaFetchError) as error:
            self.fetch()

        self.assertNotIn("mock-key", str(error.exception))

    def test_invalid_json(self):
        self.response.read.return_value = b"invalid json"

        with self.assertRaises(CwaFetchError):
            self.fetch()

    def test_invalid_payload(self):
        for payload in [
            [],
            {"success": "false"},
            {}
        ]:
            with self.subTest(payload=payload):
                self.response.read.return_value = (
                    json.dumps(payload).encode("utf-8")
                )

                with self.assertRaises(CwaFetchError):
                    self.fetch()

    def test_oversized_response(self):
        self.response.read.return_value = (
            b"x" * (MAX_RESPONSE_BYTES + 1)
        )

        with self.assertRaises(CwaFetchError):
            self.fetch()

    def test_redirect_disabled(self):
        handler = NoRedirect()

        result = handler.redirect_request(
            None,
            None,
            302,
            "redirect",
            {},
            "https://example.invalid"
        )

        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
