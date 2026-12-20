
"""B 模組排程交接入口測試。"""

import json
import subprocess
import sys
import unittest
from datetime import datetime

from contracts.v1.validate import SIM, Receiver, encode, time
from sunset.integration_demo import demo_schedule


class TestIntegrationDemo(unittest.TestCase):

    def test_demo_passes_receiver(self):
        message, _ = demo_schedule()

        receiver = Receiver()

        result = receiver.accept(
            encode(message),
            receiver.topic("schedule"),
            time(SIM["now"])
        )

        self.assertEqual(result["schema_version"], "1.1")
        self.assertEqual(result["data_source"], "simulation")
        self.assertEqual(len(result["days"]), 3)
        self.assertTrue(result["calibration"]["valid"])
        self.assertEqual(result["calibration"]["n"], 3)
        self.assertEqual(
            result["calibration"]["offset_min"], -5.0
        )

    def test_cli_single_json(self):
        process = subprocess.run(
            [
                sys.executable,
                "-m",
                "sunset.integration_demo"
            ],
            capture_output=True,
            check=True
        )

        message = json.loads(process.stdout)

        self.assertEqual(
            process.stdout,
            encode(message) + b"\n"
        )

        self.assertEqual(process.stderr, b"")
        self.assertEqual(message["kind"], "schedule")

    def test_demo_integer_second_precision(self):
        message, _ = demo_schedule()

        timestamps = [
            message["timestamp"],
            message["updated_at"],
            message["valid_until"]
        ]

        for day in message["days"]:
            for field in [
                "calc_sunrise",
                "calc_sunset",
                "cwa_sunrise",
                "cwa_sunset"
            ]:
                timestamps.append(day[field])

        for field in [
            "frozen_at",
            "predicted_dark",
            "predicted_ready",
            "s1_ready"
        ]:
            timestamps.append(
                message["calibration"][field]
            )

        for value in timestamps:
            with self.subTest(value=value):
                self.assertEqual(
                    datetime.fromisoformat(value).microsecond,
                    0
                )


if __name__ == "__main__":
    unittest.main()
