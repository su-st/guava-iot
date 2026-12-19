
"""日照排程產生及契約驗證，目前僅支援離線模擬。"""

import argparse
from datetime import timedelta
from pathlib import Path

from contracts.v1.validate import BASE, SIM, Receiver, encode, time
from sunset.compare import compare_day


DEFAULT_FIXTURE = BASE / "examples/valid/schedule.json"


def generate(path):
    """保留共同框架原有的排程驗證入口。"""

    receiver = Receiver()

    return receiver.accept(
        Path(path).read_bytes(),
        receiver.topic("schedule"),
        time(SIM["now"])
    )


def build_schedule(path, site, official_records, observations):
    """產生連續三日排程及獨立的資料失效原因。"""

    # R5 自我校正尚未實作，不得默默忽略已提供的觀測資料
    if observations:
        raise NotImplementedError("R5 自我校正尚未完成")

    message = generate(path)

    if message["data_source"] != "simulation":
        raise ValueError("目前只允許模擬排程")

    if site.get("site_id") != message["site_id"]:
        raise ValueError("場域識別不一致")

    updated_at = time(message["updated_at"])
    today = updated_at.date()

    days = []
    reasons = []

    # 依更新日期建立昨日、今日、明日的連續排程
    for offset in (-1, 0, 1):
        day = today + timedelta(days=offset)

        fields, result_reasons = compare_day(
            day,
            site,
            official_records
        )

        days.append(fields)

        reasons.append({
            "date": day.isoformat(),
            **result_reasons
        })

    message["days"] = days

    # 正常來源使用同一來源的完整跨夜資料
    current_day = days[1]
    next_day = days[2]

    if current_day["calc_valid"] and next_day["calc_valid"]:
        normal_source = "FIELD"

    elif current_day["cwa_valid"] and next_day["cwa_valid"]:
        normal_source = "CWA"

    else:
        normal_source = "NONE"

    # 尚未完成 R5，不產生虛假的校正預測
    message["calibration"].update({
        "target_date": today.isoformat(),
        "training_dates": [],
        "n": 0,
        "frozen_at": updated_at.isoformat(),
        "offset_min": None,
        "predicted_dark": None,
        "predicted_ready": None,
        "valid": False,
        "normal_source": normal_source,
        "calibration_source": "CWA",
        "s1_ready": None
    })

    # 產生後使用共同契約驗證器檢查
    receiver = Receiver()

    validated_message = receiver.accept(
        encode(message),
        receiver.topic("schedule"),
        time(SIM["now"])
    )

    return validated_message, reasons


def calculate(site, official_records, observations):
    """使用共同模擬基準產生已驗證的排程。"""

    message, _ = build_schedule(
        DEFAULT_FIXTURE,
        site,
        official_records,
        observations
    )

    return message


if __name__ == "__main__":
    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--fixture",
        default=DEFAULT_FIXTURE
    )

    args = parser.parse_args()

    print(encode(generate(args.fixture)).decode())
