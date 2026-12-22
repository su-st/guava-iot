
"""日照排程及 R5 校正：離線模擬與 CWA 展示實測檔案。"""

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

from jsonschema.exceptions import ValidationError

from contracts.v1.validate import BASE, SIM, Receiver, encode, time
from sunset.compare import compare_day
from sunset.measured_schedule import build_measured_schedule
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
    cutoff=None,
    measured_config=None,
    target_date=None,
    now=None
):
    """產生三日排程及校正結果，保留失效原因。"""

    if measured_config is not None:
        if (
            path is not None or site is not None or observations
            or session_id or cutoff is not None
        ):
            raise ValueError("展示實測排程不可混入模擬樣板、場域計算或校正資料")
        return build_measured_schedule(
            official_records,
            target_date=target_date,
            config=measured_config,
            now=now
        )

    if target_date is not None or now is not None:
        raise ValueError("模擬排程維持原本固定時間")

    if observations and not session_id:
        raise ValueError("有觀測資料時必須指定量測場次")

    message = generate(path)

    if message["data_source"] != "simulation":
        raise ValueError("此入口僅接受模擬；實測須明確提供 measured_config")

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


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--fixture", help="既有模擬樣板驗證")
    mode.add_argument("--measured-config", help="C/D 核定的本機實測設定 JSON")
    parser.add_argument("--date", help="實測目標日 YYYY-MM-DD（臺灣當日）")
    parser.add_argument("--cwa-file", help="官方 A-B0062-001 原始 JSON")
    parser.add_argument("--output", help="實測排程輸出路徑（不得覆蓋）")
    args = parser.parse_args()

    if args.measured_config is None:
        if args.date or args.cwa_file or args.output:
            parser.error("實測參數須搭配 --measured-config")
        print(encode(generate(args.fixture or DEFAULT_FIXTURE)).decode())
        return

    if not (args.date and args.cwa_file and args.output):
        parser.error("實測模式必須指定 --date、--cwa-file、--output")

    try:
        config = json.loads(
            Path(args.measured_config).read_text(encoding="utf-8-sig")
        )
        payload = json.loads(
            Path(args.cwa_file).read_text(encoding="utf-8-sig")
        )
        message, _ = build_schedule(
            None, None, payload, [],
            measured_config=config,
            target_date=date.fromisoformat(args.date)
        )
        # 驗證全部通過後才建立檔案，不覆蓋已交付版本。
        with Path(args.output).open("xb") as stream:
            stream.write(encode(message) + b"\n")
    except (ValueError, TypeError, OSError, ValidationError) as error:
        parser.exit(2, f"Measured schedule rejected: {error}\n")

    print("Measured schedule JSON OK; pending D validation")


if __name__ == "__main__":
    main()
