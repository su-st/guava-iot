"""正式日照資料預覽，不直接發布控制排程。"""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from sunset.compare import compare_day


def build_preview(target_day, site, payload, county):
    days = []
    diagnostics = []

    for offset in (-1, 0, 1):
        day = target_day + timedelta(days=offset)

        fields, reasons = compare_day(
            day, site, payload, county
        )

        days.append(fields)
        diagnostics.append({
            "date": day.isoformat(),
            **reasons
        })

    if all(day["calc_valid"] for day in days[1:]):
        source = "FIELD"
    elif all(day["cwa_valid"] for day in days[1:]):
        source = "CWA"
    else:
        source = "NONE"

    return {
        "kind": "field_schedule_preview",
        "target_date": target_day.isoformat(),
        "timezone": "Asia/Taipei",
        "county": county,
        "normal_source_candidate": source,
        "site_confirmed": site.get("confirmed") is True,
        "days": days,
        "diagnostics": diagnostics
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--date", required=True)
    parser.add_argument("--cwa-file", required=True)
    parser.add_argument("--site-file")
    parser.add_argument("--county", default="屏東縣")
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    payload = json.loads(
        Path(args.cwa_file).read_text(encoding="utf-8-sig")
    )

    site = {
        "confirmed": False,
        "timezone": "Asia/Taipei"
    }

    if args.site_file:
        site = json.loads(
            Path(args.site_file).read_text(
                encoding="utf-8-sig"
            )
        )

    result = build_preview(
        date.fromisoformat(args.date),
        site,
        payload,
        args.county
    )

    Path(args.output).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8"
    )

    print("Field schedule preview OK")


if __name__ == "__main__":
    main()