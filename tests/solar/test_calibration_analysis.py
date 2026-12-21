import json
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from sunset.calibration_analysis import analyze


def make_row(day, offset):
    sunset = datetime.fromisoformat(
        f"{day}T17:22:00+08:00"
    )
    dark = sunset + timedelta(minutes=offset)
    confirmed = dark + timedelta(seconds=120)

    return {
        "data_source": "simulation",
        "site_id": "sim-site",
        "session_id": "sim1",
        "config_version": "sim-c1",
        "date": day,
        "calibration_source": "CWA",
        "sunset_ref": sunset.isoformat(),
        "dark_start": dark.isoformat(),
        "dark_confirmed": confirmed.isoformat(),
        "normal_ready": confirmed.isoformat(),
        "valid": "true",
        "exclude_reason": ""
    }


class TestCalibrationAnalysis(unittest.TestCase):

    def setUp(self):
        self.packet = json.loads(
            Path(
                "sunset/examples/schedule.simulation.json"
            ).read_text(encoding="utf-8")
        )

        self.rows = [
            make_row("2026-12-19", -4),
            make_row("2026-12-20", -5),
            make_row("2026-12-21", -6),
            make_row("2026-12-22", -4)
        ]

        self.settings = {
            "data_source": "simulation",
            "site_id": "sim-site",
            "session_id": "sim1",
            "config_version": "sim-c1",
            "frozen_at": datetime.fromisoformat(
                "2026-12-22T10:00:00+08:00"
            ),
            "dark_s": 120,
            "cutoff": datetime.fromisoformat(
                "2026-12-23T06:30:00+08:00"
            )
        }

    def run_analysis(self):
        return analyze(
            self.rows,
            self.packet,
            **self.settings
        )

    def test_independent_evaluation(self):
        result = self.run_analysis()
        prediction = result["prediction"]
        evaluation = result["independent_evaluation"]

        self.assertTrue(prediction["valid"])
        self.assertEqual(prediction["n"], 3)
        self.assertEqual(prediction["offset_min"], -5)
        self.assertTrue(evaluation["available"])
        self.assertAlmostEqual(
            evaluation["dark_abs_error_min"], 1
        )
        self.assertAlmostEqual(
            evaluation["decision_abs_error_min"], 1
        )

    def test_no_future_training(self):
        self.rows.append(
            make_row("2026-12-23", 100)
        )

        result = self.run_analysis()

        self.assertEqual(
            result["prediction"]["training_dates"],
            [
                "2026-12-19",
                "2026-12-20",
                "2026-12-21"
            ]
        )

        self.assertEqual(
            result["prediction"]["offset_min"], -5
        )

    def test_insufficient_training(self):
        self.rows = self.rows[:1]
        result = self.run_analysis()

        self.assertFalse(result["prediction"]["valid"])
        self.assertFalse(
            result["independent_evaluation"]["available"]
        )

    def test_missing_evaluation(self):
        self.rows.pop()
        result = self.run_analysis()

        self.assertTrue(result["prediction"]["valid"])
        self.assertFalse(
            result["independent_evaluation"]["available"]
        )

    def test_duplicate_evaluation(self):
        self.rows.append(self.rows[-1].copy())
        result = self.run_analysis()

        self.assertFalse(
            result["independent_evaluation"]["available"]
        )

    def test_wrong_reference(self):
        self.rows[-1]["sunset_ref"] = (
            "2026-12-22T17:21:00+08:00"
        )

        result = self.run_analysis()

        self.assertFalse(
            result["independent_evaluation"]["available"]
        )

    def test_missing_cutoff(self):
        self.settings["cutoff"] = None
        result = self.run_analysis()

        self.assertFalse(result["prediction"]["valid"])


if __name__ == "__main__":
    unittest.main()