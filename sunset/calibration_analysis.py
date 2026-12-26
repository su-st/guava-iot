"""R5 離線校正與獨立日期誤差分析。"""

import argparse
import json
from datetime import date, datetime, timedelta
from pathlib import Path

from sunset.calibration import (
    load_observations,
    select_training_offsets,
    predict_calibration,
    parse_observation_time
)


def analyze(
    rows,
    packet,
    *,
    data_source,
    site_id,
    session_id,
    config_version,
    frozen_at,
    dark_s,
    cutoff
):
    # 禁止將正式與模擬資料混合
    if data_source == "simulation":
        if packet.get("data_source") != "simulation":
            raise ValueError("模擬觀測必須搭配模擬排程")

        target = date.fromisoformat(
            packet["calibration"]["target_date"]
        )
        source = packet["calibration"]["normal_source"]

    elif data_source == "measured":
        if packet.get("kind") != "field_schedule_preview":
            raise ValueError("實測分析須使用正式日照預覽")

        target = date.fromisoformat(packet["target_date"])
        source = packet["normal_source_candidate"]

    else:
        raise ValueError("不支援的資料來源")

    days = {
        day["date"]: day for day in packet["days"]
    }

    target_day = days[target.isoformat()]
    next_day = days[(target + timedelta(days=1)).isoformat()]

    settings = {
        "site_id": site_id,
        "session_id": session_id,
        "config_version": config_version,
        "dark_s": dark_s,
        "data_source": data_source
    }

    training = select_training_offsets(
        rows,
        target_date=target,
        frozen_at=frozen_at,
        **settings
    )

    cutoff_reason = None

    if not (
        target_day["cwa_valid"]
        and next_day["cwa_valid"]
    ):
        cutoff = None
        cutoff_reason = "官方跨夜資料不完整"

    elif cutoff is not None:
        upper = datetime.fromisoformat(
            next_day["cwa_sunrise"]
        )

        if (
            target_day["calc_valid"]
            and next_day["calc_valid"]
        ):
            upper = min(
                upper,
                datetime.fromisoformat(
                    next_day["calc_sunrise"]
                )
            )

        if cutoff.utcoffset() != timedelta(hours=8):
            cutoff = None
            cutoff_reason = "截止時間時區錯誤"

        elif cutoff > upper:
            cutoff = None
            cutoff_reason = "截止時間超出日出界線"

    prediction, reason = predict_calibration(
        training,
        target_day=target_day,
        normal_source=source,
        frozen_at=frozen_at,
        dark_s=dark_s,
        cutoff=cutoff,
        cal_version="r5-analysis-v2"
    )

    evaluation = {
        "available": False,
        "observed_dark": None,
        "dark_abs_error_min": None,
        "decision_abs_error_min": None,
        "reason": "尚無有效預測或獨立驗證資料"
    }

    # 目標日資料只供事後評分，不能參與訓練
    if prediction["valid"]:
        reference_rows = []

        next_date = target + timedelta(days=1)
        evaluation_time = datetime.fromisoformat(
            f"{next_date}T00:00:00+08:00"
        )

        for row in rows:
            if row.get("date") != target.isoformat():
                continue

            checked = select_training_offsets(
                [row],
                target_date=next_date,
                frozen_at=evaluation_time,
                **settings
            )

            if checked.n == 1:
                reference_rows.append(row)

        if len(reference_rows) == 1:
            row = reference_rows[0]

            try:
                recorded_sunset = parse_observation_time(
                    row["sunset_ref"], target
                )

                official_sunset = datetime.fromisoformat(
                    target_day["cwa_sunset"]
                )

                if recorded_sunset != official_sunset:
                    raise ValueError("獨立驗證的官方日落基準不一致")

                observed = parse_observation_time(
                    row["dark_start"], target
                )

                predicted = datetime.fromisoformat(
                    prediction["predicted_dark"]
                )

                evaluation.update({
                    "available": True,
                    "observed_dark": observed.isoformat(),
                    "dark_abs_error_min": abs(
                        (predicted - observed).total_seconds()
                    ) / 60,
                    "reason": None
                })

                if row.get("normal_ready"):
                    ready = parse_observation_time(
                        row["normal_ready"], target
                    )

                    confirmed = parse_observation_time(
                        row["dark_confirmed"], target
                    )

                    if ready >= confirmed:
                        predicted_ready = datetime.fromisoformat(
                            prediction["predicted_ready"]
                        )

                        evaluation["decision_abs_error_min"] = abs(
                            (predicted_ready - ready).total_seconds()
                        ) / 60

            except (ValueError, TypeError, KeyError) as error:
                evaluation["reason"] = str(error)

    return {
        "kind": "r5_offline_analysis",
        "data_source": data_source,
        "prediction": prediction,
        "prediction_reason": cutoff_reason or reason,
        "excluded": training.excluded,
        "independent_evaluation": evaluation
    }


def main():
    parser = argparse.ArgumentParser()

    parser.add_argument("--observations", required=True)
    parser.add_argument("--schedule", required=True)
    parser.add_argument("--data-source", required=True)
    parser.add_argument("--site-id", required=True)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--config-version", required=True)
    parser.add_argument("--frozen-at", required=True)
    parser.add_argument("--dark-s", type=int, required=True)
    parser.add_argument("--cutoff")
    parser.add_argument("--output", required=True)

    args = parser.parse_args()

    rows = load_observations(args.observations)

    packet = json.loads(
        Path(args.schedule).read_text(encoding="utf-8-sig")
    )

    result = analyze(
        rows,
        packet,
        data_source=args.data_source,
        site_id=args.site_id,
        session_id=args.session_id,
        config_version=args.config_version,
        frozen_at=datetime.fromisoformat(args.frozen_at),
        dark_s=args.dark_s,
        cutoff=(
            datetime.fromisoformat(args.cutoff)
            if args.cutoff else None
        )
    )

    Path(args.output).write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8"
    )

    print("R5 offline analysis OK")


if __name__ == "__main__":
    main()