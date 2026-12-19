"""v1.1 已驗證排程轉桌面核心欄位。"""
import re

from contracts.v1.validate import time


def epoch(value):
    return int(time(value).timestamp()) if value else 0


def has_subsecond(value):
    # datetime 只保留六位小數。先檢查已驗證的原字串，允許 .000，拒絕任何非零尾數。
    return value is not None and re.search(r"\.0*[1-9]", value) is not None


def schedule_epoch(value):
    if has_subsecond(value):
        raise ValueError("SUBSECOND_UNSUPPORTED")
    return epoch(value)


def fields(m):
    t, c = m["threshold"], m["calibration"]
    if t["unit"] != "ADC":
        raise ValueError("unit")
    # Python 的整數可超過 C++ int64_t，單精度讀值也須可精確表示整數門檻。
    if not 0 <= m["schedule_version"] < 2**63 or t["valid_max"] > 2**24:
        raise ValueError("numeric_range")
    values = [int(m["schedule_version"])]
    values.extend(schedule_epoch(m[k]) for k in ("updated_at", "timestamp", "valid_until"))
    for d in m["days"]:
        values.append(epoch(d["date"]+"T00:00:00+08:00"))
        values.extend(schedule_epoch(d[k]) for k in ("calc_sunrise", "calc_sunset", "cwa_sunrise", "cwa_sunset"))
    values.extend([t["valid_min"], t["on_below"], t["off_above"], t["valid_max"],
                   int(t["direction"] == "BRIGHTER_LOW"), epoch(c["target_date"]+"T00:00:00+08:00")])
    values.extend(schedule_epoch(c[k]) for k in ("frozen_at", "predicted_dark", "predicted_ready", "s1_ready"))
    return values + [c["offset_min"] or 0, ("NONE", "FIELD", "CWA").index(c["normal_source"])]
