"""v1.1 已驗證排程轉桌面核心欄位。"""
import re
import math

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


def dark_seconds(minutes):
    """只在偏差秒域消除最多 1 ns 的整秒浮點尾差，不改寫原始偏差。"""
    try:
        seconds = float(minutes) * 60
    except OverflowError as exc:
        raise ValueError("numeric_range") from exc
    if not math.isfinite(seconds):
        raise ValueError("numeric_range")
    nearest = round(seconds)
    return nearest if abs(seconds - nearest) <= 1e-9 else math.ceil(seconds)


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
    if c["valid"]:
        ref = next((d["cwa_sunset"] for d in m["days"] if d["date"] == c["target_date"]), None)
        if not ref or schedule_epoch(c["predicted_dark"]) - schedule_epoch(ref) != dark_seconds(c["offset_min"]):
            raise ValueError("prediction")
    return values + [c["offset_min"] or 0, ("NONE", "FIELD", "CWA").index(c["normal_source"])]
