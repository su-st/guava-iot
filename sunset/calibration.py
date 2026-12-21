
"""R5 每日校正資料篩選及三日偏差計算。"""

import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from statistics import mean


@dataclass
class TrainingResult:
    training_dates: list[str]
    offset_min: float | None
    excluded: list[dict]

    @property
    def n(self):
        return len(self.training_dates)

    @property
    def valid(self):
        return self.n == 3 and self.offset_min is not None


def load_observations(path):
    """讀取共同格式 CSV，空欄保留為空字串。"""

    with open(path, encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def parse_observation_time(value, day):
    """檢查觀測時間的日期及時區。"""

    timestamp = datetime.fromisoformat(value)

    if timestamp.utcoffset() != timedelta(hours=8):
        raise ValueError("觀測時間時區錯誤")

    if timestamp.date() != day:
        raise ValueError("觀測時間與資料日期不一致")

    return timestamp


def select_training_offsets(
    rows,
    *,
    target_date: date,
    frozen_at: datetime,
    site_id: str,
    session_id: str,
    config_version: str,
    dark_s: int,
    data_source: str = "simulation"
):
    """只選取相同條件、目標日之前最近三個有效日。"""

    if frozen_at.utcoffset() != timedelta(hours=8):
        raise ValueError("凍結時間時區錯誤")

    if frozen_at.date() > target_date:
        raise ValueError("凍結時間晚於目標日期")

    if dark_s <= 0:
        raise ValueError("低光持續時間必須大於零")

    eligible = {}
    excluded = []

    for row in rows:
        raw_date = row.get("date")

        try:
            day = date.fromisoformat(raw_date)

            if day >= target_date:
                raise ValueError("目標日或未來資料不得參與訓練")

            if row.get("data_source") != data_source:
                raise ValueError("資料來源不一致")

            if row.get("site_id") != site_id:
                raise ValueError("場域不一致")

            if row.get("session_id") != session_id:
                raise ValueError("量測場次不一致")

            if row.get("config_version") != config_version:
                raise ValueError("設定版本不一致")

            if row.get("calibration_source") != "CWA":
                raise ValueError("校正來源不是官方日落")

            if str(row.get("valid")).lower() != "true":
                raise ValueError(
                    row.get("exclude_reason") or "觀測資料無效"
                )

            if row.get("exclude_reason"):
                raise ValueError("有效旗標與排除原因矛盾")

            sunset_ref = parse_observation_time(
                row.get("sunset_ref"), day
            )

            dark_start = parse_observation_time(
                row.get("dark_start"), day
            )

            dark_confirmed = parse_observation_time(
                row.get("dark_confirmed"), day
            )

            duration = (
                dark_confirmed - dark_start
            ).total_seconds()

            if duration < dark_s:
                raise ValueError("低光持續時間不足")

            if dark_confirmed > frozen_at:
                raise ValueError("觀測確認時間晚於凍結時間")

            # 由原始時間重新計算偏差
            offset = (
                dark_start - sunset_ref
            ).total_seconds() / 60

            eligible.setdefault(day, []).append(offset)

        except (ValueError, TypeError) as error:
            excluded.append({
                "date": raw_date,
                "reason": str(error)
            })

    # 同一日期有多筆有效紀錄時，不任意挑選
    unique_days = {}

    for day, offsets in eligible.items():
        if len(offsets) != 1:
            excluded.append({
                "date": day.isoformat(),
                "reason": "同日有效紀錄重複"
            })
        else:
            unique_days[day] = offsets[0]

    selected_days = sorted(unique_days)[-3:]

    offset_min = None

    if len(selected_days) == 3:
        offset_min = mean(
            unique_days[day] for day in selected_days
        )

    return TrainingResult(
        training_dates=[
            day.isoformat() for day in selected_days
        ],
        offset_min=offset_min,
        excluded=excluded
    )


def predict_calibration(
    training: TrainingResult,
    *,
    target_day: dict,
    normal_source: str,
    frozen_at: datetime,
    dark_s: int,
    cutoff: datetime | None,
    cal_version: str
):
    """產生 R5 預測與獨立 S1 候選時間，不控制燈具。"""

    from math import ceil, isfinite

    target = date.fromisoformat(target_day["date"])

    result = {
        "target_date": target.isoformat(),
        "cal_version": cal_version,
        "training_dates": training.training_dates.copy(),
        "n": training.n,
        "frozen_at": frozen_at.isoformat(),
        "offset_min": None,
        "predicted_dark": None,
        "predicted_ready": None,
        "valid": False,
        "normal_source": normal_source,
        "calibration_source": "CWA",
        "s1_ready": None
    }

    if not training.valid:
        return result, "未滿三個有效校正日"

    if cutoff is None:
        return result, "截止時間尚未確認"

    if normal_source not in ("FIELD", "CWA"):
        return result, "正常控制來源不可用"

    if not target_day.get("cwa_valid"):
        return result, "目標日官方日落資料不可用"

    try:
        if dark_s <= 0:
            raise ValueError("低光持續時間無效")

        if not isfinite(training.offset_min):
            raise ValueError("平均偏差不是有限數值")

        if frozen_at.utcoffset() != timedelta(hours=8):
            raise ValueError("凍結時間時區錯誤")

        if cutoff.utcoffset() != timedelta(hours=8):
            raise ValueError("截止時間時區錯誤")

        if frozen_at.date() > target:
            raise ValueError("凍結時間晚於目標日期")

        if any(
            date.fromisoformat(day) >= target
            for day in training.training_dates
        ):
            raise ValueError("訓練資料包含目標日或未來日期")

        official_sunset = parse_observation_time(
            target_day["cwa_sunset"],
            target
        )

        if normal_source == "FIELD":
            if not target_day.get("calc_valid"):
                raise ValueError("田區計算來源不可用")

            normal_sunset = parse_observation_time(
                target_day["calc_sunset"],
                target
            )

        else:
            normal_sunset = official_sunset

        # R5 固定使用官方日落作為校正基準
        offset_seconds = training.offset_min * 60.0

        if not isfinite(offset_seconds):
            raise ValueError("offset_seconds must be finite")

        nearest_second = round(offset_seconds)

        if abs(offset_seconds - nearest_second) <= 1e-9:
            rounded_seconds = nearest_second
        else:
            rounded_seconds = ceil(offset_seconds)

        predicted_dark = (
            official_sunset
            + timedelta(seconds=rounded_seconds)
        )

        if predicted_dark.date() != target:
            raise ValueError("預測天暗時間超出目標日期")

        dark_ready = (
            predicted_dark + timedelta(seconds=dark_s)
        )

        # 正常預測與 S1 候選分開計算
        predicted_ready = max(
            normal_sunset,
            dark_ready
        )

        s1_ready = max(
            official_sunset,
            dark_ready
        )

        if predicted_ready >= cutoff or s1_ready >= cutoff:
            raise ValueError("預測時間已達截止界線")

    except (ValueError, TypeError, KeyError, OverflowError) as error:
        return result, str(error)

    result.update({
        "offset_min": training.offset_min,
        "predicted_dark": predicted_dark.isoformat(),
        "predicted_ready": predicted_ready.isoformat(),
        "s1_ready": s1_ready.isoformat(),
        "valid": True
    })

    return result, None
