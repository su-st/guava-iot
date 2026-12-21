
"""R5 整秒相容性測試資料產生器，僅使用合成資料。"""

import json
from datetime import datetime, timedelta
from pathlib import Path

from contracts.v1.validate import SIM, Receiver, encode, time
from sunset.integration_demo import demo_schedule
from sunset.calibration import TrainingResult, predict_calibration


CASES = [
    ("positive_fraction", 0.25, 1),
    ("negative_fraction", -0.25, 0),
    ("positive_integer", 1.0, 1),
    ("negative_integer", -1.0, -1),
    ("positive_near_integer", 1.0 + 5e-10, 1),
    ("negative_near_integer", -1.0 + 5e-10, -1),
    ("positive_outside_tolerance", 1.0 + 1e-8, 2),
    ("negative_outside_tolerance", -1.0 + 1e-8, 0),
    ("cross_day", 398 * 60 - 0.5, None)
]


def main():
    output = Path(__file__).parent / "examples" / "r5_precision"
    output.mkdir(parents=True, exist_ok=True)

    manifest = []

    for name, seconds, expected in CASES:
        message, _ = demo_schedule()
        original = message["calibration"]

        training = TrainingResult(
            training_dates=original["training_dates"],
            offset_min=seconds / 60,
            excluded=[]
        )

        result, reason = predict_calibration(
            training,
            target_day=message["days"][1],
            normal_source=original["normal_source"],
            frozen_at=datetime.fromisoformat(
                original["frozen_at"]
            ),
            dark_s=SIM["dark_s"],
            cutoff=datetime.fromisoformat(
                "2026-12-23T06:30:00+08:00"
            ),
            cal_version=original["cal_version"]
        )

        assert result["valid"] == (expected is not None)

        if expected is not None:
            official = datetime.fromisoformat(
                message["days"][1]["cwa_sunset"]
            )

            expected_dark = official + timedelta(
                seconds=expected
            )

            assert result["offset_min"] == training.offset_min
            assert result["predicted_dark"] == expected_dark.isoformat()

        message["calibration"] = result

        receiver = Receiver()

        verified = receiver.accept(
            encode(message),
            receiver.topic("schedule"),
            time(SIM["now"])
        )

        filename = f"{name}.json"
        (output / filename).write_bytes(encode(verified))

        manifest.append({
            "case": name,
            "file": filename,
            "input_offset_min": training.offset_min,
            "expected_offset_seconds": expected,
            "valid": result["valid"],
            "reason": reason
        })

        print(f"{name}: OK")

    (output / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8"
    )


if __name__ == "__main__":
    main()
