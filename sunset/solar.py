
"""依日期及座標估算田區日出日落時間。"""

from calendar import isleap
from datetime import date, datetime, time, timedelta, timezone
from math import acos, cos, sin, tan, radians, degrees, pi, isfinite

TAIPEI_TZ = timezone(timedelta(hours=8))


def calculate_solar_times(day: date, latitude: float, longitude: float):
    """回傳田區日出及日落時間（臺灣時間）。"""

    if not isfinite(latitude) or not isfinite(longitude):
        raise ValueError("座標必須為有限數值")

    if not -90 < latitude < 90 or not -180 <= longitude <= 180:
        raise ValueError("座標超出有效範圍")

    # 依閏年調整全年天數
    days_in_year = 366 if isleap(day.year) else 365
    day_number = day.timetuple().tm_yday

    gamma = 2 * pi * (day_number - 1) / days_in_year

    # 均時差（分鐘）
    eqtime = 229.18 * (
        0.000075
        + 0.001868 * cos(gamma)
        - 0.032077 * sin(gamma)
        - 0.014615 * cos(2 * gamma)
        - 0.040849 * sin(2 * gamma)
    )

    # 太陽赤緯（弧度）
    declination = (
        0.006918
        - 0.399912 * cos(gamma)
        + 0.070257 * sin(gamma)
        - 0.006758 * cos(2 * gamma)
        + 0.000907 * sin(2 * gamma)
        - 0.002697 * cos(3 * gamma)
        + 0.001480 * sin(3 * gamma)
    )

    lat = radians(latitude)

    # 日出日落天頂角，包含近似折射修正
    cos_hour_angle = (
        cos(radians(90.833))
        / (cos(lat) * cos(declination))
        - tan(lat) * tan(declination)
    )

    if not -1 <= cos_hour_angle <= 1:
        raise ValueError("此日期與座標無法取得一般日出日落時間")

    hour_angle = degrees(acos(cos_hour_angle))

    # 將 UTC 分鐘換算成臺灣時間（UTC+8）
    solar_noon = 720 - 4 * longitude - eqtime + 480

    sunrise_min = round(solar_noon - 4 * hour_angle)
    sunset_min = round(solar_noon + 4 * hour_angle)

    midnight = datetime.combine(day, time.min, tzinfo=TAIPEI_TZ)

    sunrise = midnight + timedelta(minutes=sunrise_min)
    sunset = midnight + timedelta(minutes=sunset_min)

    return sunrise, sunset
