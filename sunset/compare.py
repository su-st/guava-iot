
"""田區日照與中央氣象署日出日沒時間比對。"""

from datetime import date

from sunset.solar import calculate_solar_times
from sunset.cwa import parse_cwa_day


def compare_day(
    day: date,
    site: dict,
    cwa_payload: dict,
    county: str = "屏東縣"
):
    """產生日照欄位及獨立的資料失效原因。"""

    calc_rise = None
    calc_set = None
    calc_reason = None

    # 未確認的田區座標不得作為正常計算來源
    if site.get("confirmed") is not True:
        calc_reason = "田區座標尚未核定"

    elif site.get("timezone") != "Asia/Taipei":
        calc_reason = "田區時區不符合規格"

    else:
        try:
            calc_rise, calc_set = calculate_solar_times(
                day,
                site.get("latitude"),
                site.get("longitude")
            )

            if (
                calc_rise.date() != day
                or calc_set.date() != day
                or calc_rise >= calc_set
            ):
                raise ValueError("田區日照時間不符合日期或順序")

        except (ValueError, TypeError, OverflowError) as error:
            calc_rise = None
            calc_set = None
            calc_reason = str(error)

    # 官方資料獨立驗證
    official = parse_cwa_day(cwa_payload, day, county)

    calc_valid = calc_rise is not None and calc_set is not None

    rise_diff = None
    set_diff = None

    # 兩個來源都有效才計算差值
    if calc_valid and official.valid:
        rise_diff = round(
            (calc_rise - official.sunrise).total_seconds() / 60
        )

        set_diff = round(
            (calc_set - official.sunset).total_seconds() / 60
        )

    fields = {
        "date": day.isoformat(),

        "calc_sunrise": (
            calc_rise.isoformat() if calc_valid else None
        ),
        "calc_sunset": (
            calc_set.isoformat() if calc_valid else None
        ),

        "cwa_sunrise": (
            official.sunrise.isoformat() if official.valid else None
        ),
        "cwa_sunset": (
            official.sunset.isoformat() if official.valid else None
        ),

        "rise_diff_min": rise_diff,
        "set_diff_min": set_diff,

        "calc_valid": calc_valid,
        "cwa_valid": official.valid,

        "calc_source": "FIELD" if calc_valid else None,
        "cwa_source": "A-B0062-001" if official.valid else None
    }

    # 失效原因獨立保存，不擅自增加共同契約欄位
    reasons = {
        "calc_reason": calc_reason,
        "cwa_reason": official.reason
    }

    return fields, reasons
