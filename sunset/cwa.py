
"""中央氣象署日出日沒資料解析，預設離線使用。"""

import re
from dataclasses import dataclass
from datetime import date, datetime, time

from sunset.solar import TAIPEI_TZ


@dataclass(frozen=True)
class CwaDay:
    sunrise: datetime | None
    sunset: datetime | None
    reason: str | None = None

    @property
    def valid(self) -> bool:
        return (
            self.sunrise is not None
            and self.sunset is not None
            and self.reason is None
        )


def parse_clock(day: date, value: str) -> datetime:
    """將官方 HH:MM 時間轉為完整臺灣時間。"""

    if not isinstance(value, str):
        raise ValueError("時間資料缺失")

    if not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise ValueError("時間格式錯誤")

    return datetime.combine(
        day,
        time.fromisoformat(value),
        tzinfo=TAIPEI_TZ
    )


def parse_cwa_day(
    payload: dict,
    day: date,
    county: str = "屏東縣"
) -> CwaDay:
    """依縣市及日期解析單日官方日出日落資料。"""

    if not isinstance(payload, dict):
        return CwaDay(None, None, "資料格式錯誤")

    success = payload.get("success")

    if success is not True and success != "true":
        return CwaDay(None, None, "官方資料取得失敗")

    try:
        locations = payload["records"]["locations"]["location"]
    except (KeyError, TypeError):
        return CwaDay(None, None, "缺少縣市資料結構")

    if not isinstance(locations, list):
        return CwaDay(None, None, "縣市資料格式錯誤")

    matches = [
        item for item in locations
        if isinstance(item, dict)
        and item.get("CountyName") == county
    ]

    if len(matches) != 1:
        return CwaDay(None, None, "縣市缺失或重複")

    records = matches[0].get("time")

    if not isinstance(records, list):
        return CwaDay(None, None, "缺少每日時間資料")

    matches = [
        item for item in records
        if isinstance(item, dict)
        and item.get("Date") == day.isoformat()
    ]

    if len(matches) != 1:
        return CwaDay(None, None, "日期缺失或重複")

    record = matches[0]

    try:
        sunrise = parse_clock(day, record.get("SunRiseTime"))
        sunset = parse_clock(day, record.get("SunSetTime"))
    except ValueError as error:
        return CwaDay(None, None, str(error))

    if sunrise >= sunset:
        return CwaDay(None, None, "日出日落順序錯誤")

    return CwaDay(sunrise, sunset)
