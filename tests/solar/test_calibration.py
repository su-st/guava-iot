
"""R5 校正訓練資料測試，全部使用模擬資料。"""

import unittest
from datetime import date, datetime, timedelta

from sunset.calibration import select_training_offsets


def make_row(day, offset):
    """建立單日模擬觀測資料。"""

    sunset = datetime.fromisoformat(
        f"{day}T17:22:00+08:00"
    )

    dark_start = sunset + timedelta(minutes=offset)
    dark_confirmed = dark_start + timedelta(minutes=2)

    return {
        "data_source": "simulation",
        "site_id": "sim-site",
        "session_id": "sim1",
        "config_version": "sim-c1",
        "calibration_source": "CWA",
        "date": day,
        "sunset_ref": sunset.isoformat(),
        "dark_start": dark_start.isoformat(),
        "dark_confirmed": dark_confirmed.isoformat(),
        "valid": "true",
        "exclude_reason": ""
    }


class TestCalibration(unittest.TestCase):

    def train(self, rows, frozen_at=None):

        if frozen_at is None:
            frozen_at = datetime.fromisoformat(
                "2026-12-22T10:00:00+08:00"
            )

        return select_training_offsets(
            rows,
            target_date=date(2026, 12, 22),
            frozen_at=frozen_at,
            site_id="sim-site",
            session_id="sim1",
            config_version="sim-c1",
            dark_s=120
        )

    def test_insufficient_days(self):
        result = self.train([
            make_row("2026-12-21", -2)
        ])

        self.assertEqual(result.n, 1)
        self.assertFalse(result.valid)
        self.assertIsNone(result.offset_min)

    def test_latest_three_days(self):
        result = self.train([
            make_row("2026-12-18", 1),
            make_row("2026-12-19", -2),
            make_row("2026-12-20", 3),
            make_row("2026-12-21", -4)
        ])

        self.assertEqual(
            result.training_dates,
            ["2026-12-19", "2026-12-20", "2026-12-21"]
        )

        self.assertEqual(result.n, 3)
        self.assertTrue(result.valid)
        self.assertAlmostEqual(result.offset_min, -1.0)

    def test_no_future_data(self):
        result = self.train([
            make_row("2026-12-19", -2),
            make_row("2026-12-20", 3),
            make_row("2026-12-21", -4),
            make_row("2026-12-22", 20),
            make_row("2026-12-23", 30)
        ])

        self.assertEqual(result.n, 3)
        self.assertAlmostEqual(result.offset_min, -1.0)
        self.assertEqual(len(result.excluded), 2)

    def test_mismatched_conditions(self):
        conditions = {
            "data_source": "measured",
            "site_id": "other-site",
            "session_id": "other-session",
            "config_version": "other-config",
            "calibration_source": "FIELD"
        }

        for field, value in conditions.items():
            with self.subTest(field=field):
                row = make_row("2026-12-21", -2)
                row[field] = value

                result = self.train([row])

                self.assertEqual(result.n, 0)
                self.assertFalse(result.valid)
                self.assertEqual(len(result.excluded), 1)

    def test_invalid_observation(self):
        invalid_row = make_row("2026-12-20", -2)

        invalid_row["valid"] = "false"
        invalid_row["exclude_reason"] = "模擬資料缺樣"

        short_row = make_row("2026-12-21", -2)

        start = datetime.fromisoformat(
            short_row["dark_start"]
        )

        short_row["dark_confirmed"] = (
            start + timedelta(minutes=1)
        ).isoformat()

        result = self.train([invalid_row, short_row])

        self.assertEqual(result.n, 0)
        self.assertEqual(len(result.excluded), 2)

    def test_duplicate_date(self):
        result = self.train([
            make_row("2026-12-19", -2),
            make_row("2026-12-20", 3),
            make_row("2026-12-21", -4),
            make_row("2026-12-21", -5)
        ])

        self.assertEqual(result.n, 2)
        self.assertFalse(result.valid)

    def test_frozen_time(self):
        row = make_row("2026-12-21", -2)

        frozen_at = datetime.fromisoformat(
            "2026-12-21T16:00:00+08:00"
        )

        result = self.train([row], frozen_at)

        self.assertEqual(result.n, 0)
        self.assertFalse(result.valid)
        self.assertEqual(len(result.excluded), 1)

    def test_invalid_timezone(self):
        row = make_row("2026-12-21", -2)
        row["dark_start"] = "2026-12-21T17:20:00+00:00"

        result = self.train([row])

        self.assertFalse(result.valid)
        self.assertEqual(result.n, 0)
        self.assertEqual(len(result.excluded), 1)


if __name__ == "__main__":
    unittest.main()
