"""有人看管的低壓展示站設定。只驗證、產生私人建置及核對排程，不存取 COM，不上傳或擦除。

  python -B tools/demo_station.py check            驗證 .venv/demo/demo.local.json
  python -B tools/demo_station.py schedule <檔案>  核對 B 交付的當日排程，不發布
  python -B tools/demo_station.py build            A 的修改檔套用並提交後才可建置
"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import station_read as base

ROOT = base.ROOT
PRIVATE = ROOT / ".venv/demo"
CONFIG = PRIVATE / "demo.local.json"
TEMPLATE = ROOT / "firmware/board_demo/demo.example.json"
RELAY = ROOT / "firmware/guava_controller/src/drivers/esp32_relay_output.hpp"
PROBES = {"resistive_fork": "ResistiveFork", "capacitive_v12": "CapacitiveV12"}
TPE = timezone(timedelta(hours=8))
require = base.require


def whole(v, low, high):
    return type(v) is int and low <= v <= high


def validate(cfg, now):
    spec = json.loads(TEMPLATE.read_text("utf8"))
    require(type(cfg) is dict and cfg.keys() == spec.keys(), "fields")
    s, d = cfg["station"], cfg["demo"]
    require(type(s) is dict and s.keys() == spec["station"].keys(), "station")
    # 沿用唯讀站全部檢查，不放寬任何一項。
    base.validate(dict(s, mode="station_read"), now)
    require(s["clock_ttl"] > 10800, "clock_ttl")
    # 整秒校時本來就可能差一兩秒，過小會讓正常校時被拒。
    require(2 <= s["max_jump"] <= 10, "max_jump")
    # 燈旁拔線或未亮時，要等這段時間才關燈鎖定。
    require(s["feedback_timeout"] <= 10, "feedback_timeout")
    require(re.fullmatch(r"demo-[A-Za-z0-9_-]{1,70}", s["approved_config"]), "approved_config")
    require(type(d) is dict and d.keys() == spec["demo"].keys(), "demo")
    for k in ("supervised", "low_voltage_led_only", "external_off_resistor"):
        require(d[k] is True, k)
    require(d["relay_gpio"] == 25 and type(d["relay_gpio"]) is int, "relay_gpio")
    require(d["relay_contact"] == "NO", "relay_contact")
    require(d["relay_coil_v"] == 5 and type(d["relay_coil_v"]) is int, "relay_coil_v")
    require(type(d["relay_active_low"]) is bool, "relay_active_low")
    # 空接電壓必須與觸發極性一致：低電位觸發的 IN 會被模組拉高，高電位觸發則接近 0。
    # 中間值或矛盾代表極性或接線不明，填反會讓燈在開機時就亮。
    low, high = (2000, 3300) if d["relay_active_low"] else (0, 800)
    require(whole(d["relay_in_idle_mv"], low, high), "relay_in_idle_mv")
    require(whole(d["boot_trials"], 20, 10000), "boot_trials")
    require(whole(d["boot_glitches"], 0, 0), "boot_glitches")
    require(whole(d["max_on_s"], 30, 1800), "max_on_s")
    # C 的命令期限固定 30 秒、手動 OFF 租期 600 秒。站台上限較小時會整包丟棄且沒有 ACK。
    require(s["ttl"] >= 30, "ttl")
    require(s["lease"] >= 600, "lease")
    require(type(d["phase1_passed"]) is bool, "phase1_passed")
    require(type(d["manual_on"]) is bool and (not d["manual_on"] or d["phase1_passed"]), "manual_on")
    require(whole(d["manual_max_s"], 0, 900), "manual_max_s")
    # 手動須先到期回 AUTO，不能先碰到單次亮燈上限而鎖定。
    require(not d["manual_on"] or 30 <= d["manual_max_s"] <= min(s["lease"], d["max_on_s"] - 10), "manual_max_s")
    require(d["soil_probe"] in PROBES, "soil_probe")
    require(whole(d["dark_s"], 10, 600) and whole(d["bright_s"], 5, 600), "light_time")
    require(whole(d["suspect_s"], 2, s["gap_s"]), "suspect_s")
    require(whole(d["sunrise_margin_s"], 0, 7200), "sunrise_margin_s")
    a, l = d["ambient"], d["lamp"]
    for name, part in (("ambient", a), ("lamp", l)):
        require(type(part) is dict and part.keys() == spec["demo"][name].keys(), name)
        require(all(whole(v, 0, 60000) for k, v in part.items() if k != "shielded"), name)
    # 越亮讀值越低：拔線 < 有效下限 <= 亮 < 暗 < 有效上限。拔線判定要留至少 40 的餘裕。
    require(a["disconnected_max"] + 40 <= a["valid_min"] <= a["bright_raw"], "ambient_disconnected")
    require(a["bright_raw"] + 100 <= a["dark_raw"] < a["valid_max"], "ambient_threshold")
    # 上限太低會把真正的黑夜當成感測故障。
    require(4000 <= a["valid_max"] <= 4095, "ambient_threshold")
    require(l["shielded"] is True, "lamp_shield")
    require(l["disconnected_max"] + 40 <= l["on_min"] <= l["on_max"], "lamp_disconnected")
    require(l["on_max"] + 100 <= l["off_min"] <= l["off_max"] < 4095, "lamp_band")
    require(2 <= l["samples"] <= 20 and l["settle_ms"] >= 100 and l["max_gap_ms"] > s["adc_ms"], "lamp_time")
    # 燈具回饋必須來得及在逾時前累積足夠樣本，否則每次開燈都會被鎖定。
    require(l["settle_ms"] + (l["samples"] + 1) * s["adc_ms"] < s["feedback_timeout"] * 1000, "feedback_timeout")


def threshold(d):
    """將人員量到的原始 ADC 換成契約門檻。核心會把 BRIGHTER_LOW 反轉後再比較。"""
    a = d["ambient"]
    flip = lambda raw: a["valid_max"] - raw + a["valid_min"]
    return dict(valid_min=a["valid_min"], on_below=flip(a["dark_raw"]),
                off_above=flip(a["bright_raw"]), valid_max=a["valid_max"])


def header(cfg):
    s, d = cfg["station"], cfg["demo"]
    l = d["lamp"]
    b = lambda v: str(v).lower()
    return base.header(s) + f"""
inline const Demo* localDemo() {{
    static Demo d{{}};
    d.station=*localStation();
    auto& s=d.station;
    s.soil.installed=Probe::{PROBES[d['soil_probe']]};
    s.night={{{d['sunrise_margin_s']},-1}};
    s.policy.dark={d['dark_s']}; s.policy.bright={d['bright_s']}; s.policy.suspect_s={d['suspect_s']};
    auto& o=s.optics;
    o.approved=true; o.ambient_independent=true; o.adc_max=4095;
    o.disconnected_max={l['disconnected_max']};
    o.on_min={l['on_min']}; o.on_max={l['on_max']}; o.off_min={l['off_min']}; o.off_max={l['off_max']};
    o.settle_ms={l['settle_ms']}; o.max_age_ms={s['adc_age']}; o.max_pair_skew_ms=0;
    o.max_gap_ms={l['max_gap_ms']}; o.required_samples={l['samples']};
    d.gate.supervised={b(d['supervised'])}; d.gate.lowVoltageOnly={b(d['low_voltage_led_only'])};
    d.gate.bootOffVerified={b(d['boot_trials'] >= 20 and d['boot_glitches'] == 0)};
    d.gate.maxOnMs={d['max_on_s']}*1000LL;
    d.relayActiveLow={b(d['relay_active_low'])}; d.manualOn={b(d['manual_on'])}; d.manualMaxS={d['manual_max_s']};
    return &d;
}}
"""


def schedule(cfg, raw, now):
    """以共同契約與展示設定核對排程。回傳今晚的開始與截止時間。"""
    from jsonschema import ValidationError
    from contracts.v1.validate import SIM, Receiver, time as stamp
    s, d = cfg["station"], cfg["demo"]
    rx = Receiver(dict(SIM, data_source="measured", device_boot="dev-offline-check", host_boot=s["host_boot"]))
    try:
        m = rx.accept(raw, "guava/esp01/schedule", now, True)
    except ValidationError:
        raise ValueError("schema") from None
    require(m["config_version"] == s["approved_config"], "approved_config")
    t = m["threshold"]
    require(t["unit"] == "ADC" and t["direction"] == "BRIGHTER_LOW" and
            {k: t[k] for k in ("valid_min", "on_below", "off_above", "valid_max")} == threshold(d), "threshold")
    today, tomorrow = m["days"][1], m["days"][2]
    require(today["date"] == now.date().isoformat(), "schedule_date")
    # S0 只認官方資料，今日日落與明日日出必須成對。
    require(today["cwa_valid"] and tomorrow["cwa_valid"], "schedule_cwa")
    start = stamp(today["cwa_sunset"])
    stop = stamp(tomorrow["cwa_sunrise"]) - timedelta(seconds=d["sunrise_margin_s"])
    return start, min(stop, stamp(m["valid_until"]))


def inventory():
    out = PRIVATE / "build/demo_relay"
    images = {0x1000: out/"bootloader.bin", 0x8000: out/"partitions.bin",
              0xe000: ROOT/".venv/board-pio/packages/framework-arduinoespressif32/tools/partitions/boot_app0.bin",
              0x10000: out/"firmware.bin"}
    require(base.digest(images[0x8000]) == base.PART, "partition")
    for (address, path), end in zip(images.items(), (0x8000, 0x9000, 0x10000, 0x150000)):
        require(0 < path.stat().st_size <= end-address, "image")
    return dict(commit=base.git("rev-parse", "HEAD"), config=base.digest(CONFIG), target="demo_relay",
                images={hex(a): [p.relative_to(ROOT).as_posix(), base.digest(p)] for a, p in images.items()})


def main(args):
    require(args in (["check"], ["build"]) or (len(args) == 2 and args[0] == "schedule"), "command")
    require(PRIVATE.resolve() == PRIVATE and CONFIG.resolve() == CONFIG, "path")
    base.git("check-ignore", ".venv/demo/demo.local.json")
    cfg = json.loads(CONFIG.read_text("utf-8-sig"), object_pairs_hook=base.unique)
    validate(cfg, int(time.time()))
    print("展示站設定格式通過。未確認實板，也不代表核准燒錄")
    print("網頁手動 ON", f"開啟，單次最長 {cfg['demo']['manual_max_s']} 秒（交 C）" if cfg["demo"]["manual_on"] else "關閉")
    print("排程門檻（交 B）", json.dumps(threshold(cfg["demo"])))
    if args[0] == "schedule":
        start, stop = schedule(cfg, Path(args[1]).read_bytes(), datetime.now(TPE))
        print("排程通過，可自動開燈時段", start.isoformat(), "→", stop.isoformat())
    if args != ["build"]:
        return
    require(RELAY.is_file() and "ambient_independent" in RELAY.with_name("lamp_optical.hpp").read_text("utf8"), "a_patch")
    require(not base.git("status", "--porcelain"), "clean clone")
    require(not (PRIVATE/"build").exists() and not (PRIVATE/"inventory.json").exists(), "fresh directory")
    with (PRIVATE/"private_demo.hpp").open("x", encoding="ascii") as f:
        f.write(header(cfg))
    env = {k: v for k, v in os.environ.items() if not k.startswith("PLATFORMIO_")}
    env.update(PLATFORMIO_CORE_DIR=str(ROOT/".venv/board-pio"), PLATFORMIO_BUILD_DIR=str(PRIVATE/"build"),
               PLATFORMIO_SETTING_ENABLE_TELEMETRY="false",
               PLATFORMIO_BUILD_FLAGS="-DGUAVA_LOCAL_DEMO=1 -I.venv/demo")
    subprocess.run([ROOT/".venv/board-tools/Scripts/pio.exe", "run", "-c", "firmware/demo.ini", "-j", "3"],
                   env=env, cwd=ROOT, check=True)
    with (PRIVATE/"inventory.json").open("x", encoding="utf8") as f:
        json.dump(inventory(), f, indent=2)
    print("僅產生私人映像與 inventory.json，未授權寫入")


SAFE = {"schema", "fields", "station", "demo", "clock", "timing", "identity", "duplicate", "wifi", "command", "path", "isolation",
        "clean clone", "fresh directory", "partition", "image", "a_patch", "light_time", "ambient_disconnected",
        "ambient_threshold", "lamp_shield", "lamp_disconnected", "lamp_band", "lamp_time", "threshold",
        "schedule_date", "schedule_cwa", "expired", "source", "gap", "coverage", "solar_date", "delta", "training",
        "route", "boot", "old_schedule", "size", "timezone"}

if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except ValueError as e:
        # 只回報固定欄位名，不輸出設定內容。
        spec = json.loads(TEMPLATE.read_text("utf8"))
        if str(e) in SAFE | spec["station"].keys() | spec["demo"].keys():
            print("檢查項目", e)
        sys.exit("驗證失敗，停止。")
    except (OSError, TypeError, KeyError, subprocess.SubprocessError):
        sys.exit("停止。請在本機核對設定、排程檔與建置條件，不要公開私人內容。")
