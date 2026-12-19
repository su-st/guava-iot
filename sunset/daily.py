
"""日照排程及 R5 校正，目前僅支援離線模擬。"""

import argparse
from datetime import timedelta
from pathlib import Path

from contracts.v1.validate import BASE, SIM, Receiver, encode, time
from sunset.compare import compare_day
from sunset.calibration import (
    select_training_offsets,
    predict_calibration
)


DEFAULT_FIXTURE = BASE / "examples/valid/schedule.json"


def generate(path):
    """保留共同框架原有的排程驗證入口。"""

    receiver = Receiver()

    return receiver.accept(
        Path(path).read_bytes(),
        receiver.topic("schedule"),
        time(SIM["now"])
    )


def build_schedule(
    path,
    site,
    official_records,
    observations,
    *,
    session_id=None,
    cutoff=None
):
    """產生三日排程及校正結果，保留失效原因。"""

    if observations and not session_id:
        raise ValueError("有觀測資料時必須指定量測場次")

    message = generate(path)

    if message["data_source"] != "simulation":
        raise ValueError("目前只允許模擬排程")

    if site.get("site_id") != message["site_id"]:
        raise ValueError("場域識別不一致")

    updated_at = time(message["updated_at"])
    today = updated_at.date()

    days = []
    reasons = []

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

    current_day = days[1]
    next_day = days[2]

    if current_day["calc_valid"] and next_day["calc_valid"]:
        normal_source = "FIELD"

    elif current_day["cwa_valid"] and next_day["cwa_valid"]:
        normal_source = "CWA"

    else:
        normal_source = "NONE"

    # 選取目標日期之前最近三個有效校正日
    training = select_training_offsets(
        observations or [],
        target_date=today,
        frozen_at=updated_at,
        site_id=site["site_id"],
        session_id=session_id or "",
        config_version=message["config_version"],
        dark_s=SIM["dark_s"],
        data_source="simulation"
    )

    # S1 必須具有完整官方跨夜資料
    effective_cutoff = cutoff
    cutoff_reason = None

    if not (
        current_day["cwa_valid"]
        and next_day["cwa_valid"]
    ):
        effective_cutoff = None
        cutoff_reason = "官方跨夜排程不完整"

    elif cutoff is not None:
        if cutoff.utcoffset() != timedelta(hours=8):
            effective_cutoff = None
            cutoff_reason = "截止時間時區錯誤"
        else:
            upper_limit = time(next_day["cwa_sunrise"])

            if (
                current_day["calc_valid"]
                and next_day["calc_valid"]
            ):
                upper_limit = min(
                    upper_limit,
                    time(next_day["calc_sunrise"])
                )

            if cutoff > upper_limit:
                effective_cutoff = None
                cutoff_reason = "截止時間超出較早日出界線"

    # 真實截止設定尚未核定，不自行補值
    calibration, prediction_reason = predict_calibration(
        training,
        target_day=current_day,
        normal_source=normal_source,
        frozen_at=updated_at,
        dark_s=SIM["dark_s"],
        cutoff=effective_cutoff,
        cal_version="sim-r5-v1"
    )

    message["calibration"] = calibration

    # 診斷資訊留在封包之外，不改共同契約欄位
    reasons.append({
        "type": "calibration",
        "date": today.isoformat(),
        "reason": cutoff_reason or prediction_reason,
        "excluded": training.excluded
    })

    receiver = Receiver()

    validated_message = receiver.accept(
        encode(message),
        receiver.topic("schedule"),
        time(SIM["now"])
    )

    return validated_message, reasons


def calculate(
    site,
    official_records,
    observations,
    *,
    session_id=None,
    cutoff=None
):
    """使用共同模擬基準產生已驗證的排程。"""

    message, _ = build_schedule(
        DEFAULT_FIXTURE,
        site,
        official_records,
        observations,
        session_id=session_id,
        cutoff=cutoff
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
