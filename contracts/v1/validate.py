"""v1.1 接收端，依可信環境選擇路由，沒有輸出驅動。"""
from datetime import date, datetime, timedelta
from pathlib import Path
import json
from jsonschema import Draft202012Validator, FormatChecker

BASE = Path(__file__).parent
def load(path):
    return json.loads(Path(path).read_text(encoding="utf8"))

SCHEMA = load(BASE / "messages.schema.json")
Draft202012Validator.check_schema(SCHEMA)
VALIDATOR = Draft202012Validator(SCHEMA, format_checker=FormatChecker())
SIM = load(BASE.parents[1] / "config/simulation.json")
LIMITS = dict(telemetry=2048, event=4096, status=1024, schedule=4096, command=1024, ack=1024)

def encode(m):
    return json.dumps(m, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()

def require(test, reason):
    if not test:
        raise ValueError(reason)

def time(s):
    t = datetime.fromisoformat(s)
    require(t.utcoffset() == timedelta(hours=8), "timezone")
    return t

def schedule(m, now):
    updated = time(m["updated_at"])
    require(updated <= time(m["timestamp"]) <= now < time(m["valid_until"]), "expired")
    require(m["source"] == "SIMULATION" if m["data_source"] == "simulation"
            else m["source"] != "SIMULATION", "source")
    dates = [date.fromisoformat(d["date"]) for d in m["days"]]
    if m["data_source"] == "measured":
        sources = [name for key,name in (("calc_valid","FIELD"),("cwa_valid","CWA"))
                   if any(d[key] for d in m["days"])]
        require(m["source"] == "+".join(sources) and
                not m["config_version"].lower().startswith(("sim-", "replay-")), "source")
    require(all(b-a == timedelta(days=1) for a,b in zip(dates,dates[1:])), "gap")
    require(dates[1] == updated.date() and dates[0] <= now.date() <= dates[-1], "coverage")
    for d in m["days"]:
        for k in ("calc", "cwa"):
            if d[k+"_valid"]:
                rise, setting = [time(d[k+"_"+x]) for x in ("sunrise","sunset")]
                require(rise.date().isoformat() == d["date"] == setting.date().isoformat()
                        and rise < setting, "solar_date")
        if d["calc_valid"] and d["cwa_valid"]:
            for x in ("rise","set"):
                delta = time(d["calc_sun"+x])-time(d["cwa_sun"+x])
                require(abs(delta.total_seconds()/60-d[x+"_diff_min"]) < 1e-6, "delta")
    c = m["calibration"]
    target = date.fromisoformat(c["target_date"])
    require(target in dates and len(c["training_dates"]) == c["n"]
            and all(date.fromisoformat(d) < target for d in c["training_dates"])
            and time(c["frozen_at"]) <= updated, "training")
    r = m["threshold"]
    require(r["valid_min"] <= r["on_below"] < r["off_above"] <= r["valid_max"]
            and r["version"] == m["config_version"], "threshold")

class Receiver:
    def __init__(self, cfg=SIM):
        self.cfg = cfg
        self.ids = set()
        self.seq = -1
        self.events = {}
        self.version = -1

    def topic(self, kind):
        if self.cfg["data_source"] == "measured":
            require(self.cfg["device_id"] == "esp01" and kind in LIMITS, "route")
            return f"guava/esp01/{kind}"
        prefix = {"simulation":"sim", "replay":"replay"}[self.cfg["data_source"]]
        return f"guava/{prefix}/{self.cfg['device_id']}/{kind}"

    def accept(self, raw, topic, now, retained=None):
        cfg = self.cfg
        kind = topic.split("/")[-1]
        require(kind in LIMITS and len(raw) <= LIMITS[kind], "size")
        if cfg["data_source"] == "measured":
            boots = (cfg.get("device_boot"), cfg.get("host_boot"))
            require(all(isinstance(v,str) and v.strip() and v not in
                        (SIM["device_boot"], SIM["host_boot"]) for v in boots)
                    and boots[0] != boots[1], "boot_file")
            if kind in ("event","command"):
                require(retained is False, "retained")
        m = json.loads(raw.decode("utf8"))
        VALIDATOR.validate(m)
        encode(m)  # 排除非有限數值
        require(topic == self.topic(m["kind"]) and all(m[k] == cfg[k] for k in
                ("device_id","site_id","data_source")), "route")
        host = kind in ("command","schedule")
        require(m["boot_id"] == cfg["host_boot" if host else "device_boot"], "boot")
        if kind == "command":
            require(not retained and m["target_boot_id"] == cfg["device_boot"], "boot")
            sent, end = time(m["timestamp"]), time(m["expires_at"])
            require(sent <= now < end <= sent+timedelta(seconds=cfg["command_ttl_s"]), "stale")
            if m["lease_until"]:
                require(now < time(m["lease_until"]) <= sent+timedelta(seconds=cfg["max_lease_s"]), "lease")
            require(m["command_id"] not in self.ids and m["command_seq"] > self.seq, "duplicate")
            self.ids.add(m["command_id"])
            self.seq = m["command_seq"]
        elif kind == "schedule":
            schedule(m, now)
            require(m["schedule_version"] > self.version, "old_schedule")
            self.version = m["schedule_version"]
        elif kind == "event":
            key = m["event_id"]
            prev = self.events.get(key)
            if prev:
                require(prev["revision"] < m["revision"] and prev["phase"] != "RECOVERED"
                        and m["started_at"] == prev["started_at"], "revision")
            if m["time_valid"]:
                require(time(m["started_at"]) <= time(m["timestamp"]), "start")
            if m["recovered_at"]:
                require(time(m["started_at"]) <= time(m["recovered_at"]) <= time(m["timestamp"]), "recovery")
            self.events[key] = m
        return m
