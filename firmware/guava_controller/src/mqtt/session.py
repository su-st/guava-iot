"""D 桌面 MQTT 3.1.1 模擬會話。只接受 simulation，所有燈控決策交給 C++。"""
from collections import deque
from dataclasses import dataclass
from datetime import datetime
import json
from types import SimpleNamespace
from uuid import uuid4

from jsonschema import ValidationError
from contracts.v1.validate import SIM, LIMITS, VALIDATOR, Receiver, encode, require, time
from .snapshot import epoch, fields, has_subsecond

ZONE = time(SIM["now"]).tzinfo
HEALTH = ("MISSING", "VALID", "SUSPECT", "INVALID", "STALE", "RECOVERING")
FEEDBACK = ("UNKNOWN", "PENDING", "ON", "OFF")


def iso(seconds):
    return datetime.fromtimestamp(seconds, ZONE).isoformat() if seconds else None


@dataclass(frozen=True)
class Packet:
    topic: str
    raw: bytes
    qos: int | None = None
    retain: bool | None = None  # 未提供實收旗標，不可推定為即時事件

    def matches_qos(self, expected):
        return type(self.qos) is int and self.qos == expected


def unique(entries):
    result = dict(entries)
    require(len(entries) == len(result), "duplicate_key")
    return result


class SimulationHost(Receiver):
    """常駐模擬主機。只有本機啟動裝置時核發新身分，收到封包不會換代。"""

    def __init__(self, cfg=SIM):
        require(cfg["data_source"] == "simulation", "isolation")
        super().__init__(dict(cfg, device_boot=None))
        self.revision_gaps = []
        self.stale_revisions = []
        self.event_conflicts = []
        self.isolated_retained_events = 0
        self.qos_incidents = deque(maxlen=64)  # 桌面診斷保留最近的異常事件供人工核對
        self.qos_incident_count = 0

    @staticmethod
    def _conflict(event, prior):
        if prior:
            for key in ("event_type", "started_at"):
                if event[key] != prior[key]:
                    return key
        phase = event["phase"]
        previous = prior["phase"] if prior else None
        if event["event_type"] in ("LAMP_ON", "LAMP_OFF"):
            if previous not in (None, "REQUESTED") or phase not in ("REQUESTED", "CONFIRMED", "FAILED"):
                return "phase"
            if prior and event["command_id"] != prior["command_id"]:
                return "command_id"
            # FAILED 可已切換至保護關閉。只有確認時要求命令與回饋同時吻合。
            target = "ON" if event["event_type"] == "LAMP_ON" else "OFF"
            if phase in ("REQUESTED", "CONFIRMED") and event["lamp_command"] != target:
                return "lamp_command"
            if phase == "CONFIRMED" and event["lamp_feedback"] != target:
                return "lamp_feedback"
        elif (phase not in ("DEGRADED", "FAILED", "RECOVERED") or previous == "RECOVERED"
              or (previous == "FAILED" and phase == "DEGRADED")):
            return "phase"
        return None

    def accept(self, raw, topic, now, retained=None):
        if topic != self.topic("event"):
            return super().accept(raw, topic, now, retained)
        return self._event(raw, topic, now, retained, isolate=False)

    def consume(self, packet, now):
        """隔離非即時事件、舊修訂與衝突的新修訂，其他契約錯誤照常回報。"""
        if packet.topic != self.topic("event"):
            require(packet.matches_qos(0 if packet.topic == self.topic("telemetry") else 1), "qos")
            return self.accept(packet.raw, packet.topic, now, packet.retain)
        return self._event(packet.raw, packet.topic, now, packet.retain, isolate=True, packet=packet)

    def _event(self, raw, topic, now, retained, *, isolate, packet=None):
        # 先隔離保留事件及不明旗標，避免占用合法即時包的修訂或去重紀錄。
        if retained is not False:
            if not isolate:
                raise ValueError("retained")
            self.isolated_retained_events += 1
            return None
        require(len(raw) <= LIMITS["event"], "size")
        json.loads(raw.decode("utf8"), object_pairs_hook=unique)
        # 暫存驗證結果。來源、開機身分與時間語義均通過後，才允許比對及寫入歷史。
        event = Receiver(self.cfg).accept(raw, topic, now, retained)
        if packet is not None and not packet.matches_qos(1):
            self.qos_incident_count += 1
            self.qos_incidents.append((packet.qos, event))
            return None
        eid, revision = event["event_id"], event["revision"]
        prior = self.events.get(eid)
        last = prior["revision"] if prior else 0
        if revision <= last:
            require(isolate and (revision < last or event == prior)
                    and event["started_at"] == prior["started_at"]
                    and event["event_type"] == prior["event_type"], "revision")
            self.stale_revisions.append((eid, revision, last))
            return None
        conflict = self._conflict(event, prior)
        if conflict:
            if not isolate:
                raise ValueError(conflict)
            self.event_conflicts.append((eid, revision, conflict))
            return None
        if isolate and revision > last + 1:
            self.revision_gaps.append((eid, last + 1, revision - 1))
        self.events[eid] = event
        return event

    def start_device(self):
        device = Session(self.cfg)
        self.cfg["device_boot"] = device.cfg["device_boot"]
        return device


class Session:
    def __init__(self, cfg=SIM, capacity=8192, retry_s=10):
        require(cfg["data_source"] == "simulation", "isolation")
        # 每次冷啟動獨立產生，重連沿用同一 Session。不可用範例或上一輪的 boot_id。
        self.rx = Receiver(dict(cfg, device_boot="sim-" + uuid4().hex))
        self.cfg = self.rx.cfg
        self.capacity = capacity
        self.seq = 0
        self.commands = {}
        self.renewals = {}  # 待光學確認的事件 ID → 同向續租命令，僅本次開機
        self.active = {}
        # 只標記未排入的在案故障序號，封包沿用 active，不另存歷史佇列。
        self.deferred = set()
        self.unresolved = set()
        self.pending = {}
        require(retry_s > 0, "retry")
        self.retry_s = retry_s
        self.sent = {}
        self.online = False
        self.error = None
        self.losses = 0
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

    def _withdraw(self, seq):
        self.sent.pop(seq, None)
        self.pending.pop(seq, None)

    def enqueue(self, msg):
        packet = self.packet(msg)
        cost = sum(len(p.raw) for p in self.pending.values())
        shortage = cost + len(packet.raw) - self.capacity
        if msg["seq"] not in self.pending and shortage > 0:
            # 事件優先於 ACK（包括拒絕回覆）。只撤下傳輸副本，保留命令結果。
            # 若撤下所有 ACK 仍放不下，不白白移除其他封包。
            victims = []
            if msg["kind"] == "event":
                ack_topic = self.rx.topic("ack")
                for seq, queued in self.pending.items():
                    if queued.topic != ack_topic:
                        continue
                    victims.append(seq)
                    shortage -= len(queued.raw)
                    if shortage <= 0:
                        break
            if shortage > 0:
                if msg["seq"] not in self.deferred:
                    self.losses += 1
                if (msg["kind"] == "event" and msg["phase"] in ("FAILED", "DEGRADED")
                        and self.active.get(msg["event_id"]) is msg):
                    self.deferred.add(msg["seq"])
                return
            for seq in victims:
                self._withdraw(seq)
            self.losses += len(victims)
        self.pending[msg["seq"]] = packet
        self.deferred.discard(msg["seq"])
        # 同一指令索取原回覆時，沿用原序號和內容，再次交給傳輸層。
        self.sent.pop(msg["seq"], None)

    def publish_failed(self, seq):
        self.sent.pop(seq, None)

    def _retry_faults(self, state):
        # 先核對本輪核心結果。解除、失時換案或策略變更後不補送過去的現況。
        if not self.deferred:
            return
        current = [event for eid, event in self.active.items()
                   if event["seq"] in self.deferred
                   and int(eid.rsplit("-", 1)[1]) in state.open_ids
                   and not (event["event_type"] == "AMBIENT_FAULT"
                            and event["control_strategy"] != state.strategy)]
        self.deferred.intersection_update(event["seq"] for event in current)
        if self.online:
            for event in sorted(current, key=lambda e: (e["severity"] != "CRITICAL", e["seq"])):
                self.enqueue(event)

    def puback(self, seq):
        if seq in self.sent:
            del self.sent[seq]
            self.pending.pop(seq)

    def disconnect(self):
        self.online = False
        self.sent.clear()

    def receive(self, packet):
        topic = packet.topic
        kind = topic.split("/")[-1]
        require(kind in ("command", "schedule") and topic == self.rx.topic(kind), "route")
        require(len(topic.encode()) <= 64 and len(packet.raw) <= LIMITS[kind], "size")
        require(packet.matches_qos(1), "qos")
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
            values.append(encode(msg["config_version"]).hex())
            self.schedule = msg
            return values
        require(msg["target_boot_id"] == self.cfg["device_boot"], "boot")
        key = msg["command_id"]
        if packet.retain is not False:
            self.rejection = (msg, "RETAINED" if packet.retain is True else "RETAIN_UNKNOWN")
        elif key in self.commands:
            original, ack = self.commands[key]
            if original == msg:
                self.enqueue(ack)
            else:
                self.rejection = (msg, "ID_CONFLICT")
        elif any(has_subsecond(msg[k]) for k in ("timestamp", "lease_until", "expires_at")):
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
        self.reconnected = online and not self.online
        if not online:
            self.disconnect()
        self.online = online
        snapshot = []
        if packet and online:
            try:
                snapshot = self.receive(packet)
            except (ValidationError, ValueError, KeyError, TypeError, OverflowError, RecursionError) as exc:
                codes = {"source","route","boot","time","size","qos","numeric_range","unit",
                         "expired","gap","coverage","threshold","duplicate_key","solar_date","delta",
                         "SUBSECOND_UNSUPPORTED"}
                self.error = exc.args[0] if type(exc) is ValueError and exc.args[0] in codes else "INVALID_PACKET"
        cmd = self.command
        return ([("NONE","AUTO","ON","OFF").index(cmd["operation"]),
                 epoch(cmd["expires_at"]), epoch(cmd["lease_until"])] if cmd else [0,0,0]), snapshot

    def finish(self, s, changes, mono, sync, ambient, lamp):
        if self.schedule and not s.accepted and not self.error:
            self.error = "SCHEDULE_REJECTED"
        state = dict(mode="MANUAL" if s.manual else "AUTO", lamp_command="ON" if s.on else "OFF",
                     lamp_feedback=FEEDBACK[s.feedback])
        common = dict(schedule_version=s.version if s.version >= 0 else None, schedule_valid=not bool(s.faults & 32))

        def candidate(available, decision, at, reason):
            if reason == "NOT_INJECTED":
                return None
            return dict(available=bool(available), decision=decision, at=iso(at), reason=reason)

        detail = dict(**common, **state, config_version=s.config_version,
                      normal_source=s.source, calibration_source="CWA", control_strategy=s.strategy,
                      ambient_health=HEALTH[s.health], candidate_s1=candidate(s.a1,s.s1,s.t1,s.why1),
                      candidate_s2=candidate(s.a2,s.s2,s.t2,s.why2))
        action = dict(action=s.strategy, basis="CWA" if s.strategy=="S0" else s.source)
        existing = set(self.active)
        key = None
        if self.rejection:
            rejected, why = self.rejection
            identifier = rejected["command_id"]
            ack = self.message("ack", **state, command_id=identifier, result="REJECTED", reason=why)
            if why not in ("RETAINED", "RETAIN_UNKNOWN", "ID_CONFLICT"):
                self.commands[identifier] = rejected, ack
            self.enqueue(ack)
        if self.command:
            key = self.command["command_id"]
            ack = self.message("ack", **state, command_id=key,
                               result="ACCEPTED" if s.admitted else "REJECTED",
                               reason="CORE_ACCEPTED" if s.admitted else "CONTROL_GUARD")
            self.commands[key] = self.command, ack
            self.enqueue(ack)
        failed_commands = []
        transitions = []
        for serial, start, kind, phase, severity, reason, revision in changes:
            eid = f"{self.cfg['device_id']}-{self.cfg['device_boot']}-{serial}"
            previous = self.active.pop(eid, None)
            linked = key if phase=="REQUESTED" and s.admitted else None
            context = {**detail, **action}
            if previous:
                linked = previous["command_id"]
                renewals = self.renewals.pop(eid, ())
                if phase == "FAILED":
                    if linked:
                        failed_commands.append((linked, reason))
                    failed_commands.extend((cid, reason) for cid in renewals)
                revision = previous["revision"] + 1
                if phase=="CONFIRMED" and kind=="LAMP_ON" and (not self.now or s.strategy=="BLOCKED"):
                    # 停控時不能送出與 OFF 相矛盾的 ON 確認，保留對帳缺口。
                    self.unresolved.add(eid)
                    continue
                # 同輪反向操作時，確認的是原動作，只有光學回饋取自本輪。
                if phase=="CONFIRMED" and self.now and s.strategy!="BLOCKED":
                    context = {k:previous[k] for k in context}
                    context["lamp_feedback"] = state["lamp_feedback"]
                    reason = previous["decision_reason"] + "/OPTICAL_MATCH"
            event = self.message("event", **context, event_id=eid, revision=revision, phase=phase,
                event_type=kind, severity=severity, started_at=iso(start), decision_reason=reason,
                recovered_at=iso(self.now) if phase=="RECOVERED" else None, limitations="MOCK_ONLY",
                command_id=linked, notification_status="UNSENT")
            if revision == 1:
                self.active[eid] = event
            transitions.append(event)
        # 整輪失效的受理回覆先釋放空間，再排事件，最後才排可重查的失敗回覆。
        for cid, _ in failed_commands:
            self._withdraw(self.commands[cid][1]["seq"])
        self._retry_faults(s)
        for event in transitions:
            self.enqueue(event)
        for cid, reason in failed_commands:
            original, _ = self.commands[cid]
            failed = self.message("ack", **state, command_id=cid, result="FAILED", reason=reason)
            self.commands[cid] = original, failed
            self.enqueue(failed)
        # 缺少可信起訖的案件不能產生 RECOVERED，也不能永久佔用心跳。
        for eid in list(self.active):
            if int(eid.rsplit("-",1)[1]) not in s.open_ids:
                self.unresolved.add(eid)
                self.renewals.pop(eid, None)
                del self.active[eid]
                continue
            old = self.active[eid]
            if eid not in existing:
                continue
            # 只綁定上一輪已存在且本輪仍待確認的同向動作，不新增致動或事件。
            if (s.admitted and self.command and old["phase"] == "REQUESTED"
                    and self.command["operation"] == old["lamp_command"]):
                self.renewals.setdefault(eid, []).append(key)
            switched = old["event_type"]=="AMBIENT_FAULT" and old["control_strategy"]!=s.strategy
            resync = (self.reconnected and old["seq"] not in self.pending
                      and old["seq"] not in self.deferred)
            if not (switched or resync):
                continue
            # REQUESTED 只能是第一版。沒有可信起點時亦不能補造新起點。
            if old["phase"]=="REQUESTED" or (self.now and
                    (not old["started_at"] or epoch(old["started_at"]) > self.now)):
                if resync:
                    self.enqueue(old)
                continue
            event = self.message("event", **detail, **action, event_id=eid,
                revision=old["revision"]+1, phase=old["phase"], event_type=old["event_type"],
                severity=old["severity"], started_at=old["started_at"], recovered_at=None,
                decision_reason="STRATEGY_CHANGED" if switched else old["decision_reason"],
                limitations=old["limitations"], command_id=old["command_id"], notification_status="UNSENT")
            self.active[eid] = event
            self.enqueue(event)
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
        batch = []
        for seq, packet in self.pending.items():
            if seq not in self.sent or mono-self.sent[seq] >= self.retry_s:
                batch.append(packet)
                self.sent[seq] = mono
        return batch + [self.packet(status), self.packet(telemetry)]

    def cycle(self, runner, mono, packet=None, *, sync=0, online=True, lit=False,
              failed=False, ambient=3000, lamp=1000):
        """供已設定 Policy 的 --mqtt 桌面 runner 呼叫。每輪取一包，無包也持續本地控制。"""
        def write(*tokens):
            print(*tokens, file=runner.stdin, flush=True)

        def parse(line):
            return [int(v) if v.removeprefix("-").isdecimal() else v for v in line.split()]

        write(mono, sync, int(online))
        now = int(runner.stdout.readline())
        cmd, data = self.prepare(now, online, packet)
        # 由核心故障段觸發候選比較，未驗證的 B 映射維持停用。
        write(*cmd, int(bool(data)), int(failed), 0, int(lit), ambient, lamp, 0, 0, 0, *data)
        result, *events = runner.stdout.readline().strip().split("|")
        names = ("now accepted version frozen night stop low on calls strategy source faults ready "
                 "a1 s1 t1 why1 a2 s2 t2 why2 admitted manual health feedback")
        result, config_hex, active = result.split(":")
        state = SimpleNamespace(open_ids=parse(active), **dict(zip(names.split(), parse(result), strict=True)))
        state.config_version = json.loads(bytes.fromhex(config_hex)) if config_hex else "UNAVAILABLE"
        return state, self.finish(state, list(map(parse,events)), mono, sync, None if failed else ambient, lamp)
