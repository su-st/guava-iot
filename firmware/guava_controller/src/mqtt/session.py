"""D 桌面 MQTT 3.1.1 模擬會話。只接受 simulation，所有燈控決策交給 C++。"""
from dataclasses import dataclass
from datetime import datetime
import json
from types import SimpleNamespace

from jsonschema import ValidationError
from contracts.v1.validate import SIM, LIMITS, VALIDATOR, Receiver, encode, require, time
from .snapshot import epoch, fields

ZONE = time(SIM["now"]).tzinfo
HEALTH = ("MISSING", "VALID", "SUSPECT", "INVALID", "STALE", "RECOVERING")
FEEDBACK = ("UNKNOWN", "PENDING", "ON", "OFF")


def iso(seconds):
    return datetime.fromtimestamp(seconds, ZONE).isoformat() if seconds else None


@dataclass(frozen=True)
class Packet:
    topic: str
    raw: bytes
    qos: int = 1
    retain: bool = False


def unique(entries):
    result = dict(entries)
    require(len(entries) == len(result), "duplicate_key")
    return result


class Session:
    def __init__(self, cfg=SIM, capacity=8192):
        require(cfg["data_source"] == "simulation", "isolation")
        self.rx = Receiver(dict(cfg))
        self.cfg = self.rx.cfg
        self.capacity = capacity
        self.seq = 0
        self.commands = {}
        self.active = {}
        self.unresolved = set()
        self.pending = {}
        self.sent = set()
        self.online = False
        self.error = None
        self.losses = 0
        self.config = {}
        self.now = 0

    def packet(self, msg):
        kind = msg["kind"]
        topic = self.rx.topic(kind)
        VALIDATOR.validate(msg)
        raw = encode(msg)
        require(len(topic.encode()) <= 64 and len(raw) <= LIMITS[kind], "size")
        return Packet(topic, raw, int(kind != "telemetry"), kind == "status")

    def message(self, kind, **values):
        self.seq += 1
        return dict(schema_version="1.1", kind=kind, device_id=self.cfg["device_id"],
                    site_id=self.cfg["site_id"], data_source="simulation", boot_id=self.cfg["device_boot"],
                    seq=self.seq, timestamp=iso(self.now), time_valid=bool(self.now), **values)

    def will(self):
        # CONNECT 時尚無可信時間，遺囑不能冒充最新心跳。
        m = self.message("status", online=False, uptime_ms=0, time_source="UNKNOWN",
                         schedule_version=None, schedule_valid=False, active_event_ids=[], error="LOST")
        m.update(timestamp=None, time_valid=False)
        return self.packet(m)

    def enqueue(self, msg):
        packet = self.packet(msg)
        cost = sum(len(p.raw) for p in self.pending.values())
        if msg["seq"] not in self.pending and cost+len(packet.raw) > self.capacity:
            self.losses += 1
            return
        self.pending[msg["seq"]] = packet

    def puback(self, seq):
        if seq in self.sent:
            self.sent.remove(seq)
            self.pending.pop(seq)

    def disconnect(self):
        self.online = False
        self.sent.clear()

    def receive(self, packet):
        topic = packet.topic
        kind = topic.split("/")[-1]
        require(kind in ("command", "schedule") and topic == self.rx.topic(kind), "route")
        require(len(topic.encode()) <= 64 and len(packet.raw) <= LIMITS[kind], "size")
        require(packet.qos == 1, "qos")
        msg = json.loads(packet.raw.decode(), object_pairs_hook=unique)
        VALIDATOR.validate(msg)
        encode(msg)
        require(msg["kind"] == kind and msg["boot_id"] == self.cfg["host_boot"] and
                all(msg[k] == self.cfg[k] for k in ("site_id", "device_id", "data_source")), "source")
        now = datetime.fromtimestamp(self.now, ZONE)
        if kind == "schedule":
            require(self.now, "time")
            require(len(encode(msg["config_version"])) <= 128, "size")
            # 只有 Planner 寫入成功後才能推進版本。
            Receiver(self.cfg).accept(packet.raw, topic, now, packet.retain)
            values = fields(msg)
            self.schedule = msg
            return values
        require(msg["target_boot_id"] == self.cfg["device_boot"], "boot")
        key = msg["command_id"]
        if packet.retain:
            self.rejection = (msg, "RETAINED")
        elif key in self.commands:
            original, ack = self.commands[key]
            if original == msg:
                self.enqueue(ack)
            else:
                self.rejection = (msg, "ID_CONFLICT")
        elif any(msg[k] and time(msg[k]).microsecond for k in ("timestamp","lease_until","expires_at")):
            self.rejection = (msg, "SUBSECOND_UNSUPPORTED")
        elif not self.now:
            self.rejection = (msg, "NO_CLOCK")
        else:
            try:
                self.rx.accept(packet.raw, topic, now)
            except ValueError as exc:
                self.rejection = (msg, str(exc).upper() if str(exc) in ("duplicate","stale","lease") else "TIME")
            else:
                self.command = msg
        return []

    def prepare(self, now, online, packet):
        self.now = now
        self.command = self.schedule = self.rejection = self.error = None
        if not online:
            self.disconnect()
        self.online = online
        snapshot = []
        if packet and online:
            try:
                snapshot = self.receive(packet)
            except (ValidationError, ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
                codes = {"source","route","boot","time","size","qos","numeric_range","unit",
                         "expired","gap","coverage","threshold","duplicate_key","solar_date","delta"}
                self.error = exc.args[0] if type(exc) is ValueError and exc.args[0] in codes else "INVALID_PACKET"
        cmd = self.command
        return ([("NONE","AUTO","ON","OFF").index(cmd["operation"]),
                 epoch(cmd["expires_at"]), epoch(cmd["lease_until"])] if cmd else [0,0,0]), snapshot

    def finish(self, s, changes, mono, sync, ambient, lamp):
        if self.schedule:
            if s.accepted:
                self.config[s.version] = self.schedule["config_version"]
                self.config = {v:c for v,c in self.config.items() if v in (s.version,s.frozen)}
            elif not self.error:
                self.error = "SCHEDULE_REJECTED"
        state = dict(mode="MANUAL" if s.manual else "AUTO", lamp_command="ON" if s.on else "OFF",
                     lamp_feedback=FEEDBACK[s.feedback])
        common = dict(schedule_version=s.version or None, schedule_valid=not bool(s.faults & 32))
        detail = dict(**common, **state, config_version=self.config.get(s.frozen, "UNAVAILABLE"),
                      normal_source=s.source, calibration_source="CWA", control_strategy=s.strategy,
                      ambient_health=HEALTH[s.health], candidate_s1=None, candidate_s2=None)
        key = None
        if self.rejection:
            rejected, why = self.rejection
            identifier = rejected["command_id"]
            ack = self.message("ack", **state, command_id=identifier, result="REJECTED", reason=why)
            if why not in ("RETAINED", "ID_CONFLICT"):
                self.commands[identifier] = rejected, ack
            self.enqueue(ack)
        if self.command:
            key = self.command["command_id"]
            ack = self.message("ack", **state, command_id=key,
                               result="ACCEPTED" if s.admitted else "REJECTED",
                               reason="CORE_ACCEPTED" if s.admitted else "CONTROL_GUARD")
            self.commands[key] = self.command, ack
            self.enqueue(ack)
        for serial, start, kind, phase, severity, reason, revision in changes:
            eid = f"{self.cfg['device_id']}-{self.cfg['device_boot']}-{serial}"
            linked = self.active.get(eid)
            if phase == "REQUESTED" and s.admitted:
                linked = key
            if revision == 1:
                self.active[eid] = linked
            else:
                self.active.pop(eid, None)
            event = self.message("event", **detail, event_id=eid, revision=revision, phase=phase,
                event_type=kind, severity=severity, started_at=iso(start), decision_reason=reason,
                recovered_at=iso(self.now) if phase=="RECOVERED" else None, action=s.strategy,
                basis="CWA" if s.strategy=="S0" else s.source, limitations="MOCK_ONLY",
                command_id=linked, notification_status="UNSENT")
            self.enqueue(event)
            if linked and phase=="FAILED":
                original, _ = self.commands[linked]
                failed = self.message("ack", **state, command_id=linked, result="FAILED", reason=reason)
                self.commands[linked] = original, failed
                self.enqueue(failed)
        # 缺少可信起訖的案件不能產生 RECOVERED，也不能永久佔用心跳。
        for eid in list(self.active):
            if int(eid.rsplit("-",1)[1]) not in s.open_ids:
                self.unresolved.add(eid)
                del self.active[eid]
        if not self.online:
            return []
        source = ("NTP" if sync else "HOLDOVER") if self.now else "UNKNOWN"
        status = self.message("status", **common, online=True, uptime_ms=mono*1000,
            time_source=source, active_event_ids=list(self.active),
            error=self.error or ("OUTBOX_GAP" if self.losses else "RECONCILE" if self.unresolved else None))
        telemetry = self.message("telemetry", **detail, uptime_ms=mono*1000, time_source=source,
            firmware_version="sim-d3", decision_reason=s.strategy, ambient_raw=ambient,
            ambient_sensor_ok=HEALTH[s.health]=="VALID", ambient_lux=None, ambient_lux_estimated=None,
            lux_model_version=None, lux_reference_type=None, lux_estimate_valid=False,
            lamp_sensor_raw=lamp, lamp_sensor_role="LAMP_FEEDBACK", ambient_aux_valid=False,
            soil_raw=None, soil_relative_pct=None, temperature_c=None, humidity_pct=None,
            channel_age_ms=dict(ambient=0 if ambient is not None else None, lamp=0, soil=None, dht=None),
            channel_health=dict(lamp="VALID", soil="MISSING", dht="MISSING"))
        batch = [p for seq,p in self.pending.items() if seq not in self.sent]
        self.sent.update(self.pending)
        return batch + [self.packet(status), self.packet(telemetry)]

    def cycle(self, runner, mono, packet=None, *, sync=0, online=True, lit=False,
              failed=False, ambient=3000, lamp=1000):
        """供已設定 Policy 的 --mqtt 桌面 runner 呼叫。每輪取一包，無包也持續本地控制。"""
        def write(*tokens):
            print(*tokens, file=runner.stdin, flush=True)

        def parse(line):
            return [int(v) if v.isdecimal() else v for v in line.split()]

        write(mono, sync, int(online))
        now = int(runner.stdout.readline())
        cmd, data = self.prepare(now, online, packet)
        # 未注入候選故障，不提供任何虛構的 B 映射驗證。
        write(*cmd, int(bool(data)), int(failed), 0, int(lit), ambient, lamp, 0, 0, 0, *data)
        result, *events = runner.stdout.readline().strip().split("|")
        names = ("now accepted version frozen night stop low on calls strategy source faults ready "
                 "a1 s1 t1 why1 a2 s2 t2 why2 admitted manual health feedback")
        result, active = result.split(":")
        state = SimpleNamespace(open_ids=parse(active), **dict(zip(names.split(), parse(result), strict=True)))
        return state, self.finish(state, list(map(parse,events)), mono, sync, None if failed else ambient, lamp)
