"""B 的展示實測排程：僅產生本機 JSON，不接 MQTT 或硬體。"""

from datetime import date, datetime, timedelta

from contracts.v1.validate import LIMITS, VALIDATOR, encode, schedule, time
from sunset.cwa import parse_cwa_day
from sunset.solar import TAIPEI_TZ


def build_measured_schedule(official_records, *, target_date, config, now=None):
    """使用完整的官方三日資料及核定設定建立一晚的 measured 排程。

    now 僅供離線測試注入；正常呼叫使用本機臺灣時間。
    config 的識別、門檻和版本必須由 C/D 核定。
    校正停用，直到另有足夠且核定的實測訓練資料及截止設定。
    """

    if now is None:
        now = datetime.now(TAIPEI_TZ)
    if not isinstance(now, datetime) or now.utcoffset() != timedelta(hours=8):
        raise ValueError("產生時間必須為臺灣時間 UTC+8")

    if type(target_date) is not date or target_date != now.date():
        raise ValueError("目標日期必須是產生當日（臺灣時間）")

    if not isinstance(config, dict):
        raise ValueError("實測設定必須為 JSON 物件")

    fields = (
        "device_id", "site_id", "host_boot", "county", "config_version"
    )
    allowed_keys = set(fields) | {
        "seq", "schedule_version", "on_below", "off_above",
        "valid_min", "valid_max", "valid_until"
    }
    if set(config) - allowed_keys:
        raise ValueError("實測設定含未定義欄位")

    for key in fields:
        value = config.get(key)
        if not isinstance(value, str) or not value or value.strip() != value:
            raise ValueError(f"缺少或不合法的核定設定：{key}")

    version = config["config_version"]
    if not version.startswith("demo-") or not version[5:]:
        raise ValueError("config_version 必須為 D 核定的 demo-…")

    for key in ("seq", "schedule_version"):
        value = config.get(key)
        if type(value) is not int or value < 0:
            raise ValueError(f"缺少或不合法的核定整數：{key}")

    threshold_keys = ("on_below", "off_above", "valid_min", "valid_max")
    for key in threshold_keys:
        value = config.get(key)
        if type(value) is not int or not 0 <= value <= 4095:
            raise ValueError(f"缺少或不合法的 ADC 門檻：{key}")

    if not (
        0 < config["valid_min"] <= config["on_below"]
        < config["off_above"] <= config["valid_max"] <= 4095
    ):
        raise ValueError("ADC 門檻順序錯誤，或 valid_min 為 0")

    # 若官方回應含資料集識別，錯誤資料集不能混入。
    # 格式正確的本機 JSON 本身無法證明資料真實性，需核對取得來源。
    if isinstance(official_records, dict):
        metadata = official_records.get("result")
        if isinstance(metadata, dict) and "resource_id" in metadata:
            if metadata["resource_id"] != "A-B0062-001":
                raise ValueError("官方資料集識別不符 A-B0062-001")

    days = []
    reasons = []
    for offset in (-1, 0, 1):
        day = target_date + timedelta(days=offset)
        official = parse_cwa_day(official_records, day, config["county"])
        if not official.valid:
            raise ValueError(f"{day} 氣象署日照資料無效：{official.reason}")
        days.append({
            "date": day.isoformat(),
            "calc_sunrise": None,
            "calc_sunset": None,
            "cwa_sunrise": official.sunrise.isoformat(),
            "cwa_sunset": official.sunset.isoformat(),
            "rise_diff_min": None,
            "set_diff_min": None,
            "calc_valid": False,
            "cwa_valid": True,
            "calc_source": None,
            "cwa_source": "A-B0062-001"
        })
        reasons.append({
            "date": day.isoformat(),
            "calc_reason": "展示版指定 CWA，田區計算另行分析",
            "cwa_reason": None
        })

    # 以實際產生時間為準，不用 SIM 的日期、門檻或 boot。
    issued = now.replace(microsecond=0)
    timestamp = issued.isoformat()
    # 每晚獨立交付；到次日日出到期，避免沿用至下一個夜晚。
    valid_until = time(days[2]["cwa_sunrise"])
    if "valid_until" in config and config["valid_until"] is not None:
        valid_until = time(config["valid_until"])
        if not (
            time(days[2]["cwa_sunrise"]) <= valid_until
            <= time(days[2]["cwa_sunset"])
        ):
            raise ValueError("核定有效期限須介於次日日出與日落")

    message = {
        "schema_version": "1.1",
        "device_id": config["device_id"],
        "site_id": config["site_id"],
        "data_source": "measured",
        "boot_id": config["host_boot"],
        "seq": config["seq"],
        "timestamp": timestamp,
        "time_valid": True,
        "schedule_version": config["schedule_version"],
        "timezone": "Asia/Taipei",
        "source": "CWA",
        "updated_at": timestamp,
        "valid_until": valid_until.isoformat(),
        "days": days,
        "config_version": version,
        "calibration": {
            "target_date": target_date.isoformat(),
            "cal_version": "demo-r5-disabled-v1",
            "training_dates": [],
            "n": 0,
            "frozen_at": timestamp,
            "offset_min": None,
            "predicted_dark": None,
            "predicted_ready": None,
            "valid": False,
            "normal_source": "CWA",
            "calibration_source": "CWA",
            "s1_ready": None
        },
        "threshold": {
            "unit": "ADC",
            "direction": "BRIGHTER_LOW",
            **{key: config[key] for key in threshold_keys},
            "version": version
        },
        "lux_model_version": None,
        "kind": "schedule"
    }

    # 共用 Receiver 僅接受 simulation/replay，不修改或繞過其路由保護。
    # 檢查共同 schema、封包大小、schedule 語意；D 尚需核對正式身分、
    # 核定參數、排程序號與實板相容性。
    VALIDATOR.validate(message)
    schedule(message, now)
    if len(encode(message)) + 1 > LIMITS["schedule"]:
        raise ValueError("排程超出共同契約封包容量")

    reasons.append({
        "type": "calibration",
        "date": target_date.isoformat(),
        "reason": "展示版未核定實測校正，停用預測及 S1",
        "excluded": []
    })
    return message, reasons
