"""v1.1 已驗證排程轉桌面核心欄位。"""
from contracts.v1.validate import time


def epoch(value):
    return int(time(value).timestamp()) if value else 0


def fields(m):
    t, c = m["threshold"], m["calibration"]
    if t["unit"] != "ADC":
        raise ValueError("unit")
    # Python 的整數可超過 C++ int64_t，單精度讀值也須可精確表示整數門檻。
    if not 0 <= m["schedule_version"] < 2**63 or t["valid_max"] > 2**24:
        raise ValueError("numeric_range")
    values = [int(m["schedule_version"]), epoch(m["updated_at"]), epoch(m["timestamp"]), epoch(m["valid_until"])]
    for d in m["days"]:
        values.append(epoch(d["date"]+"T00:00:00+08:00"))
        values.extend(epoch(d[k]) for k in ("calc_sunrise", "calc_sunset", "cwa_sunrise", "cwa_sunset"))
    return values + [t["valid_min"], t["on_below"], t["off_above"], t["valid_max"],
                     int(t["direction"] == "BRIGHTER_LOW"), epoch(c["target_date"]+"T00:00:00+08:00"),
                     epoch(c["frozen_at"]), epoch(c["predicted_dark"]), epoch(c["predicted_ready"]),
                     epoch(c["s1_ready"]), c["offset_min"] or 0, ("NONE", "FIELD", "CWA").index(c["normal_source"])]
