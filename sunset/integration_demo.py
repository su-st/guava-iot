
"""B 模組整合示範：產生 MQTT v1.1 模擬日照排程。"""

import sys
from datetime import datetime, timedelta

from contracts.v1.validate import encode
from sunset.daily import DEFAULT_FIXTURE, build_schedule


def make_observation(day, offset):
    """建立合成校正資料，不代表實際量測。"""

    sunset = datetime.fromisoformat(
        f"{day}T17:22:00+08:00"
    )

    dark_start = sunset + timedelta(minutes=offset)

    return {
        "data_source": "simulation",
        "site_id": "sim-site",
        "session_id": "sim1",
        "config_version": "sim-c1",
        "calibration_source": "CWA",
        "date": day,
        "sunset_ref": sunset.isoformat(),
        "dark_start": dark_start.isoformat(),
        "dark_confirmed": (
            dark_start + timedelta(minutes=2)
        ).isoformat(),
        "valid": "true",
        "exclude_reason": ""
    }


def demo_schedule():
    """使用固定模擬條件產生並驗證三日排程。"""

    site = {
        "site_id": "sim-site",
        "confirmed": True,
        "latitude": 23.0,
        "longitude": 121.0,
        "timezone": "Asia/Taipei"
    }

    # 模擬氣象署資料格式，並非即時官方資料
    official_records = {
        "success": "true",
        "records": {
            "locations": {
                "location": [
                    {
                        "CountyName": "屏東縣",
                        "time": [
                            {
                                "Date": day,
                                "SunRiseTime": "06:31",
                                "SunSetTime": "17:22"
                            }
                            for day in [
                                "2026-12-21",
                                "2026-12-22",
                                "2026-12-23"
                            ]
                        ]
                    }
                ]
            }
        }
    }

    observations = [
        make_observation("2026-12-19", -4),
        make_observation("2026-12-20", -5),
        make_observation("2026-12-21", -6)
    ]

    # 僅供模擬使用，不代表正式核定截止時間
    cutoff = datetime.fromisoformat(
        "2026-12-23T06:30:00+08:00"
    )

    return build_schedule(
        DEFAULT_FIXTURE,
        site,
        official_records,
        observations,
        session_id="sim1",
        cutoff=cutoff
    )


def main():
    message, _ = demo_schedule()

    # 標準輸出僅保留 UTF-8 JSON，供 C、D 串接
    sys.stdout.buffer.write(encode(message) + b"\n")


if __name__ == "__main__":
    main()
