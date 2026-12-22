"""展示站測試用的合成設定與排程。不含真實網路、板號或量測值。"""
import copy
import json

from contracts.v1.validate import BASE, encode
from tools import demo_station as tool

NOW = "2026-12-22T17:25:00+08:00"


def config(now):
    c = json.loads(tool.TEMPLATE.read_text("utf8"))
    c["station"].update(isolated=True, oled=True, efuse_hex="010203040506", profile=9, ssid="offline-ssid",
        wifi_pass="offline-pass", ntp="example.invalid", broker="mqtt://192.168.1.2:1884", user="synthetic", password="offline-password",
        client_id="isolated", host_boot="demo-host", approved_config="demo-test",
        ttl=30, lease=600, earliest=now-60, latest=now+864000, clock_ttl=14400, max_jump=2, feedback_timeout=5,
        feedback_age=3, adc_ms=200, dht_ms=2500, adc_age=1500, dht_age=6000, gap_s=5, recovery_samples=5)
    c["demo"].update(supervised=True, low_voltage_led_only=True, relay_contact="NO", relay_coil_v=5,
        relay_active_low=True, relay_in_idle_mv=3200, external_off_resistor=True, boot_trials=20, boot_glitches=0,
        max_on_s=600, phase1_passed=False, manual_on=False, manual_max_s=0, soil_probe="capacitive_v12", dark_s=20, bright_s=10, suspect_s=3, sunrise_margin_s=1800,
        ambient=dict(disconnected_max=205, valid_min=250, bright_raw=2200, dark_raw=3200, valid_max=4095),
        lamp=dict(shielded=True, disconnected_max=443, on_min=800, on_max=1600, off_min=2400, off_max=3900,
                  settle_ms=300, max_gap_ms=1500, samples=3))
    return c


def schedule(demo, version=1):
    """只有官方日照的當日排程，時間合成。"""
    m = json.loads((BASE / "examples/measured/schedule.json").read_text("utf8"))
    m.update(boot_id="demo-host", source="CWA", config_version="demo-test", schedule_version=version,
             timestamp="2026-12-22T05:00:00+08:00", updated_at="2026-12-22T05:00:00+08:00")
    m["threshold"].update(tool.threshold(demo), version="demo-test")
    m["calibration"].update(frozen_at="2026-12-22T05:00:00+08:00", normal_source="CWA")
    for d in m["days"]:
        d.update(calc_valid=False, calc_sunrise=None, calc_sunset=None, calc_source=None,
                 rise_diff_min=None, set_diff_min=None,
                 cwa_sunrise=d["date"]+"T06:35:00+08:00", cwa_sunset=d["date"]+"T17:19:00+08:00")
    return copy.deepcopy(m)


if __name__ == "__main__":
    import sys
    from pathlib import Path
    out = Path(sys.argv[1])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(encode(schedule(config(1797931500)["demo"])))
