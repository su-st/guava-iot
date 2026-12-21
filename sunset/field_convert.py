"""Offline FIELD serial log to one daily R5 observation (no control or MQTT)."""

import argparse
import csv
import json
from datetime import date, datetime, timedelta, timezone
from math import isfinite
from pathlib import Path

TZ = timezone(timedelta(hours=8))
FIELDS = (
    "data_source", "site_id", "date", "session_id", "config_version",
    "normal_source", "calibration_source", "sunset_ref", "dark_start",
    "dark_confirmed", "normal_ready", "command_at", "feedback_at",
    "offset_min", "valid", "exclude_reason", "target_date", "cal_version",
)


def local_time(value, day):
    dt = datetime.fromisoformat(value)
    if dt.utcoffset() != timedelta(hours=8) or dt.date() != day:
        raise ValueError("time must be on the measurement date in UTC+8")
    return dt


def validate_settings(config):
    day = date.fromisoformat(config["date"])
    for name in ("site_id", "session_id", "device_id", "config_version",
                 "firmware_version", "notes"):
        if not isinstance(config.get(name), str) or not config[name].strip():
            raise ValueError("missing metadata: " + name)
    for name in ("dark_adc", "dark_s", "max_gap_s", "max_age_ms"):
        n = config[name]
        if isinstance(n, bool) or not isinstance(n, (int, float)) or not isfinite(n):
            raise ValueError("invalid numerical setting: " + name)
    if not 0 <= config["dark_adc"] <= 4095:
        raise ValueError("dark_adc outside ADC range")
    if not 0 < config["max_gap_s"] <= config["dark_s"] or config["max_age_ms"] <= 0:
        raise ValueError("invalid timing settings")
    if config.get("dark_compare") not in ("ge", "gt"):
        raise ValueError("approved BRIGHTER_LOW dark_compare must be ge or gt")
    if config.get("normal_source") not in ("FIELD", "CWA", "NONE"):
        raise ValueError("normal_source must be FIELD, CWA or NONE")
    start = local_time(config["window_start"], day)
    end = local_time(config["window_end"], day)
    sunset = local_time(config["sunset_ref"], day)
    if not start < end:
        raise ValueError("window_start must precede window_end")
    if (end-start).total_seconds() < config["dark_s"]:
        raise ValueError("observation window too short")
    return day, start, end, sunset


def parse_frame(line):
    cells = next(csv.reader([line], strict=True))
    if len(cells) != 27 or cells[:2] != ["FIELD", "measured"]:
        raise ValueError("invalid FIELD record (expected 27 measured fields)")
    device, boot = cells[2:4]
    ms, utc = int(cells[4]), int(cells[5])
    if not device or not boot or ms < 0 or utc < 0:
        raise ValueError("invalid FIELD identity or clock")
    if any(v not in ("0", "1") for v in cells[6:9]):
        raise ValueError("invalid FIELD state flag")
    if cells[9] not in ("ON", "OFF") or cells[10] not in ("ON", "OFF", "UNKNOWN"):
        raise ValueError("invalid FIELD lamp state")
    # Preserve the original log; only A participates in R5. B remains independent
    # evidence for lamp feedback/mapping and is not used as ambient truth.
    a_health = cells[12].upper()
    a_sample = int(cells[13])
    a = float(cells[14]) if cells[14] else None
    return device, boot, ms, utc, cells[9], cells[10], a_health, a_sample, a


def convert(lines, config):
    day, start, end, sunset = validate_settings(config)
    row = {name: "" for name in FIELDS}
    row.update(data_source="measured", site_id=config["site_id"],
               date=day.isoformat(), session_id=config["session_id"],
               config_version=config["config_version"],
               normal_source=config["normal_source"], calibration_source="CWA",
               sunset_ref=sunset.isoformat(), valid="false")
    diag = {"field_rows": 0, "non_field_lines": 0, "unsynced_rows": 0,
            "duplicate_samples": 0, "unique_samples": 0,
            "firmware_version": config["firmware_version"],
            "window_start": start.isoformat(), "window_end": end.isoformat(),
            "threshold": {"direction": "BRIGHTER_LOW", "adc": config["dark_adc"],
                          "comparison": config["dark_compare"],
                          "dark_s": config["dark_s"],
                          "max_gap_s": config["max_gap_s"],
                          "max_age_ms": config["max_age_ms"]},
            "notes": config["notes"], "boot": None,
            "time_precision": "UTC whole-second anchor plus monotonic sample offset; not subsecond wall-clock truth"}

    def fail(reason):
        row["exclude_reason"] = reason
        diag["reason"] = reason
        return row, diag

    if config.get("natural_off_verified") is not True:
        return fail("natural light and physical lamp-off window not independently verified")

    # Parse completely before analysis: malformed FIELD rows cannot be silently
    # dropped because their true position in the time line is unknown.
    frames = []
    for line_no, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line.startswith("FIELD,"):
            diag["non_field_lines"] += 1
            continue
        diag["field_rows"] += 1
        try:
            f = parse_frame(line)
            if f[0] != config["device_id"]:
                return fail(f"unexpected device at line {line_no}")
            frames.append(f)
        except (ValueError, OverflowError, csv.Error, IndexError) as error:
            return fail(f"malformed FIELD at line {line_no}: {error}")

    if not frames:
        return fail("no FIELD records")

    gap_ms = config["max_gap_s"] * 1000
    dark_ms = config["dark_s"] * 1000
    seen = {}
    boot = None
    last_ms = last_utc = previous_sample = None
    anchor_sample = anchor_time = None
    saw_bright = False
    dark_begin = None

    for device, current_boot, ms, utc, cmd, feedback, health, sampled, value in frames:
        if utc == 0:
            diag["unsynced_rows"] += 1
            if boot is not None:
                return fail("clock became invalid before low-light confirmation")
            continue
        try:
            report_time = datetime.fromtimestamp(utc, TZ)
        except (ValueError, OverflowError, OSError):
            return fail("invalid Unix UTC timestamp")
        # Assess the sample time rather than the serial report time.
        if sampled < 0 or sampled > ms:
            if start <= report_time <= end:
                return fail("invalid monotonic sample timestamp")
            continue
        approx_sample_time = report_time - timedelta(milliseconds=ms-sampled)
        if approx_sample_time < start:
            if boot is not None:
                return fail("clock moved backward before confirmation")
            continue
        if approx_sample_time > end:
            if boot is not None:
                break
            continue

        if boot is None:
            boot = current_boot
            diag["boot"] = boot
            if (approx_sample_time-start).total_seconds() > config["max_gap_s"]:
                return fail("missing samples at beginning of natural-light window")
        elif current_boot != boot:
            return fail("device rebooted inside observation window")

        if last_ms is not None:
            if ms < last_ms or utc < last_utc:
                return fail("nonmonotonic report time")
            # UTC seconds are quantized; reject notable clock discontinuities.
            if abs((utc-last_utc) - (ms-last_ms)/1000) > 2:
                return fail("UTC and monotonic clock disagree")
        last_ms, last_utc = ms, utc

        if cmd == "ON" or feedback == "ON":
            return fail("lamp reported ON inside verified natural-light window")
        if health != "VALID" or value is None or not isfinite(value) or not 0 <= value <= 4095:
            return fail("invalid ambient ADC inside observation window")
        if ms-sampled > config["max_age_ms"]:
            return fail("stale ambient sample")

        if sampled in seen:
            if seen[sampled] != value:
                return fail("conflicting duplicate ambient sample")
            diag["duplicate_samples"] += 1
            continue
        seen[sampled] = value
        diag["unique_samples"] += 1

        if previous_sample is not None and not 0 < sampled-previous_sample <= gap_ms:
            return fail("missing or out-of-order ambient samples")
        previous_sample = sampled

        if anchor_sample is None:
            anchor_sample, anchor_time = sampled, approx_sample_time
        sample_time = anchor_time + timedelta(milliseconds=sampled-anchor_sample)
        if abs((sample_time-approx_sample_time).total_seconds()) > 2:
            return fail("UTC sample time differs from monotonic anchor")
        if not start <= sample_time <= end:
            return fail("sample outside verified window")

        dark = (value >= config["dark_adc"] if config["dark_compare"] == "ge"
                else value > config["dark_adc"])
        if not dark:
            saw_bright = True
            dark_begin = None
            continue
        if not saw_bright:
            return fail("first natural-light sample is already dark")
        if dark_begin is None:
            dark_begin = sampled
        if sampled-dark_begin < dark_ms:
            continue

        dark_start = anchor_time + timedelta(milliseconds=dark_begin-anchor_sample)
        row.update(dark_start=dark_start.isoformat(),
                   dark_confirmed=sample_time.isoformat(),
                   offset_min=str((dark_start-sunset).total_seconds()/60),
                   valid="true", exclude_reason="")
        diag["reason"] = None
        diag["assessment"] = "first observed bright-to-dark transition with continuous low light"
        return row, diag

    return fail("no complete continuous low-light interval in verified window")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--settings", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    diagnostics = args.output.with_suffix(".diagnostics.json")
    paths = [args.input.resolve(), args.settings.resolve(),
             args.output.resolve(), diagnostics.resolve()]
    if len(set(paths)) != len(paths):
        parser.error("input, settings, output and diagnostics must be different paths")
    if args.output.exists() or diagnostics.exists():
        parser.error("refusing to overwrite existing output")
    try:
        cfg = json.loads(args.settings.read_text(encoding="utf-8-sig"))
        with args.input.open(encoding="utf-8-sig", errors="strict") as f:
            row, diag = convert(f, cfg)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=FIELDS)
            writer.writeheader()
            writer.writerow(row)
        with diagnostics.open("x", encoding="utf-8") as f:
            json.dump(diag, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write("\n")
    except (KeyError, ValueError, TypeError, OSError, OverflowError) as error:
        parser.error(str(error))
    print("FIELD conversion: " + ("valid" if row["valid"] == "true" else "invalid"))
    if row["exclude_reason"]:
        print(row["exclude_reason"])


if __name__ == "__main__":
    main()
