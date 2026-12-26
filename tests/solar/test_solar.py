
"""日照計算模組測試，使用模擬座標。"""

import unittest
from datetime import date, timedelta
from sunset.solar import calculate_solar_times


class TestSolar(unittest.TestCase):

    def test_simulation(self):
        sunrise, sunset = calculate_solar_times(
            date(2026, 12, 22), 23.0, 121.0
        )

        self.assertLess(sunrise, sunset)
        self.assertEqual(sunrise.utcoffset(), timedelta(hours=8))
        self.assertEqual(sunset.utcoffset(), timedelta(hours=8))

    def test_four_seasons(self):
        dates = [
            date(2026, 3, 20),
            date(2026, 6, 21),
            date(2026, 9, 22),
            date(2026, 12, 21),
        ]

        for day in dates:
            with self.subTest(day=day):
                sunrise, sunset = calculate_solar_times(
                    day, 23.0, 121.0
                )
                self.assertEqual(sunrise.date(), day)
                self.assertEqual(sunset.date(), day)
                self.assertLess(sunrise, sunset)

    def test_seasonal_day_length(self):
        summer_rise, summer_set = calculate_solar_times(
            date(2026, 6, 21), 23.0, 121.0
        )

        winter_rise, winter_set = calculate_solar_times(
            date(2026, 12, 21), 23.0, 121.0
        )

        self.assertGreater(
            summer_set - summer_rise,
            winter_set - winter_rise
        )

    def test_cross_year(self):
        for day in [date(2026, 12, 31), date(2027, 1, 1)]:
            with self.subTest(day=day):
                sunrise, sunset = calculate_solar_times(
                    day, 23.0, 121.0
                )
                self.assertEqual(sunrise.date(), day)
                self.assertEqual(sunset.date(), day)
                self.assertLess(sunrise, sunset)

    def test_leap_year(self):
        day = date(2028, 2, 29)

        sunrise, sunset = calculate_solar_times(
            day, 23.0, 121.0
        )

        self.assertEqual(sunrise.date(), day)
        self.assertEqual(sunset.date(), day)
        self.assertLess(sunrise, sunset)

    def test_invalid_coordinates(self):
        invalid_coordinates = [
            (91.0, 121.0),
            (23.0, 181.0),
            (float("nan"), 121.0),
        ]

        for latitude, longitude in invalid_coordinates:
            with self.subTest(latitude=latitude, longitude=longitude):
                with self.assertRaises(ValueError):
                    calculate_solar_times(
                        date(2026, 12, 22),
                        latitude,
                        longitude
                    )


if __name__ == "__main__":
    unittest.main()
