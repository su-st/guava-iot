"""BRIGHTER_LOW 光照分析，不控制硬體。"""

import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean


def number(value):
    try:
        result = float(value)
        if math.isfinite(result) and result >= 0:
            return result
    except (TypeError, ValueError):
        pass

    return None


def load_samples(path):
    with open(path, encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def summarize(rows):
    groups = defaultdict(list)

    for row in rows:
        key = (
            row.get("data_source", ""),
            row.get("sensor_id", ""),
            row.get("session_id", "")
        )
        groups[key].append(row)

    results = []

    for (source, sensor, session), records in groups.items():
        raw = [
            value for row in records
            if (value := number(row.get("ambient_raw"))) is not None
        ]

        results.append({
            "data_source": source,
            "sensor_id": sensor,
            "session_id": session,
            "direction": "BRIGHTER_LOW",
            "samples": len(records),
            "valid_adc": len(raw),
            "invalid_adc": len(records) - len(raw),
            "adc_min": min(raw) if raw else None,
            "adc_max": max(raw) if raw else None,
            "adc_mean": mean(raw) if raw else None,
            "reference_count": sum(
                number(row.get("reference_lux")) is not None
                for row in records
            )
        })

    return results


def linear_fit(points):
    x_mean = mean(x for x, y in points)
    y_mean = mean(y for x, y in points)

    denominator = sum(
        (x - x_mean) ** 2 for x, y in points
    )

    if denominator == 0:
        raise ValueError("ADC 樣本缺少變化")

    slope = sum(
        (x - x_mean) * (y - y_mean)
        for x, y in points
    ) / denominator

    return y_mean - slope * x_mean, slope


def evaluate(points, predict):
    errors = [
        predict(x) - y for x, y in points
    ]

    return {
        "n": len(errors),
        "MAE": mean(abs(e) for e in errors),
        "RMSE": math.sqrt(mean(e * e for e in errors))
    }


def fit_lux_models(
    rows,
    sensor_id,
    ref_device,
    train_sessions,
    validation_sessions
):
    result = {
        "available": False,
        "formal_verified": False,
        "reason": None
    }

    if not sensor_id or not ref_device:
        result["reason"] = "未指定可信參考設備及感測器"
        return result

    training = set(train_sessions)
    validation = set(validation_sessions)

    if not training or not validation or training & validation:
        result["reason"] = "需提供互不重疊的訓練與驗證場次"
        return result

    candidates = []

    for row in rows:
        if (
            row.get("sensor_id") != sensor_id
            or row.get("reference_device") != ref_device
            or row.get("reference_type") in (None, "", "none")
        ):
            continue

        raw = number(row.get("ambient_raw"))
        lux = number(row.get("reference_lux"))

        if raw is not None and lux is not None:
            candidates.append((row, raw, lux))

    selected = [
        item for item in candidates
        if item[0].get("session_id") in training | validation
    ]

    for field in (
        "data_source",
        "supply_voltage",
        "location",
        "reference_type"
    ):
        values = {row.get(field) for row, _, _ in selected}

        if len(values) != 1 or None in values or "" in values:
            result["reason"] = f"量測條件不一致或缺失：{field}"
            return result

    train = [
        (x, y) for row, x, y in selected
        if row.get("session_id") in training
    ]

    test = [
        (x, y) for row, x, y in selected
        if row.get("session_id") in validation
    ]

    if len({x for x, y in train}) < 3 or not test:
        result["reason"] = "有效訓練或驗證資料不足"
        return result

    lower = min(x for x, y in train)
    upper = max(x for x, y in train)

    valid_test = [
        (x, y) for x, y in test
        if lower <= x <= upper
    ]

    if not valid_test:
        result["reason"] = "驗證資料超出模型有效範圍"
        return result

    try:
        a, b = linear_fit(train)
        c, d = linear_fit([
            (x, math.log1p(y)) for x, y in train
        ])

        if b >= 0 or d >= 0:
            result["reason"] = "模型不符合 BRIGHTER_LOW 方向"
            return result

        linear_metrics = evaluate(
            valid_test,
            lambda x: max(0.0, a + b * x)
        )

        nonlinear_metrics = evaluate(
            valid_test,
            lambda x: max(0.0, math.expm1(c + d * x))
        )

    except (ValueError, OverflowError) as error:
        result["reason"] = str(error)
        return result

    result.update({
        "available": True,
        "model_version": "light-analysis-v1",
        "direction": "BRIGHTER_LOW",
        "reference_device": ref_device,
        "training_sessions": sorted(training),
        "validation_sessions": sorted(validation),
        "adc_range": [lower, upper],
        "training_n": len(train),
        "validation_excluded": len(test) - len(valid_test),
        "linear": {
            "intercept": a,
            "slope": b,
            **linear_metrics
        },
        "nonlinear": {
            "intercept": c,
            "slope": d,
            **nonlinear_metrics
        }
    })

    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--sensor-id")
    parser.add_argument("--reference-device")
    parser.add_argument("--train-session", action="append", default=[])
    parser.add_argument("--validation-session", action="append", default=[])

    args = parser.parse_args()
    rows = load_samples(args.input)

    report = {
        "direction": "BRIGHTER_LOW",
        "summary": summarize(rows),
        "model": fit_lux_models(
            rows,
            args.sensor_id,
            args.reference_device,
            args.train_session,
            args.validation_session
        )
    }

    Path(args.output).write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8"
    )

    print("Light analysis OK")


if __name__ == "__main__":
    main()