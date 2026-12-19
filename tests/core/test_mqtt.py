"""不啟動服務。驗證 MQTT.js、v1.1、C++、Mock 與離線重送。"""
import base64
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from contracts.v1.validate import BASE, SIM, Receiver, encode, load
from firmware.guava_controller.src.mqtt.session import Session, SimulationHost, Packet, iso
from test_planner import schedule, KEY, EPOCH, START


def incoming(m, **kw):
    # 此處建立的是合成的即時封包，保留包測試另外指定實收旗標。
    kw.setdefault("retain", False)
    kw.setdefault("qos", 0 if m["kind"] == "telemetry" else 1)
    return Packet(Receiver().topic(m["kind"]), encode(m), **kw)


def command(op="ON", n=7, now=EPOCH, **changes):
    m = load(BASE/"examples/valid/command.json")
    m.update(operation=op, command_id=f"c{n}", command_seq=n, timestamp=iso(now),
             expires_at=iso(now+60), lease_until=None if op=="AUTO" else iso(now+300))
    m.update(changes)
    return incoming(m)


def wire(client, inbound, outbound, will=None):
    def pack(p):
        return dict(topic=p.topic, raw=base64.b64encode(p.raw).decode(), qos=p.qos, retain=p.retain)
    data = dict(inbound=list(map(pack,inbound)), outbound=list(map(pack,outbound)))
    if will:
        data["will"] = dict(topic=will.topic, payload=will.raw.decode(), qos=will.qos, retain=will.retain)
    print(json.dumps(data),file=client.stdin,flush=True)
    out = client.stdout.readline()
    return [Packet(**{**p,"raw":base64.b64decode(p["raw"])}) for p in json.loads(out)]


class MqttTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=".venv", prefix="solar_")
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)
        self.rx = SimulationHost()
        self.log = []
        self.start_runner()

    def start_runner(self):
        cmd = (["wsl.exe","-d","Ubuntu","--","./.venv/runner-linux"]
               if os.environ.get("GUAVA_WSL")=="1" else [".venv/runner.exe"])
        self.runloop = subprocess.Popen([*cmd,"--mqtt",self.directory.name],
            text=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(self.stop, self.runloop)
        self.write(KEY-86400, KEY+86400*5, 3600, 5, 0, -1, SIM["dark_s"], SIM["bright_s"],
                   SIM["max_gap_s"], SIM["max_lease_s"], SIM["recovery_samples"])
        self.session = self.rx.start_device()

    def command(self, *args, **changes):
        # 僅建立新命令時取主機核定的目標。重送一律保留原始封包。
        changes.setdefault("target_boot_id", self.rx.cfg["device_boot"])
        return command(*args, **changes)

    def stop(self, runner):
        if not runner.stdin.closed:
            runner.stdin.close()
            self.assertEqual(runner.wait(timeout=10), 0)
            runner.stdout.close()

    def restart(self):
        self.stop(self.runloop)
        self.start_runner()

    def write(self, *tokens):
        print(*tokens, file=self.runloop.stdin, flush=True)

    def tick(self, t, packet=None, sync=0, online=True, lit=False, failed=False, confirm=True,
             *, ambient=3000):
        self.state, self.batch = self.session.cycle(self.runloop, t, packet, sync=sync,
                                                    online=online, lit=lit, failed=failed, ambient=ambient)
        self.messages = []
        for p in self.batch:
            m = json.loads(p.raw)
            self.assertEqual(p.topic,self.rx.topic(m["kind"]))
            self.assertEqual((p.qos,p.retain),(int(m["kind"]!="telemetry"),m["kind"]=="status"))
            if confirm:
                accepted = self.rx.consume(p,START)
                self.session.puback(m["seq"])
                if accepted is None:
                    continue
            self.messages.append(m)
        self.log.extend(self.messages)
        return [m for m in self.messages if m["kind"]=="ack"]

    def start(self):
        self.tick(0,incoming(schedule(),retain=True),EPOCH)
        self.assertTrue(self.state.accepted)

    def test_mqtt_roundtrip(self):
        client = subprocess.Popen(["node","tests/core/wire.cjs"], text=True,
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(client.stdout.close)
        self.addCleanup(client.wait,timeout=10)
        self.addCleanup(client.stdin.close)
        s, = wire(client,[incoming(schedule(),retain=True)],[],self.session.will())
        self.tick(0,s,EPOCH)
        c, = wire(client,[self.command()],self.batch)
        ack, = self.tick(1,c,confirm=False)
        self.assertEqual((ack["result"],ack["mode"],ack["lamp_feedback"]),("ACCEPTED","MANUAL","OFF"))
        self.assertEqual([m["kind"] for m in self.messages],["ack","event","status","telemetry"])
        wire(client,[],self.batch)
        for m in self.messages:
            self.session.puback(m["seq"])
        self.tick(2,lit=True)
        wire(client,[],self.batch)
        events = [m for m in self.log if m["kind"]=="event"]
        self.assertEqual([e["phase"] for e in events],["REQUESTED","CONFIRMED"])
        self.assertEqual({e["command_id"] for e in events},{"c7"})
        self.assertEqual(len({e["event_id"] for e in events}),1)
        self.assertFalse(self.session.pending)

    def test_duplicate_conflict_expiry(self):
        self.start()
        ack, = self.tick(1,self.command())
        self.tick(2,lit=True)  # 在期限內確認，61 秒只測過期重送。晚到另由 D02 測試。
        self.assertEqual(self.tick(61,self.command(),lit=True),[ack])
        conflict, = self.tick(62,self.command("OFF"),lit=True)
        self.assertEqual(conflict["reason"],"ID_CONFLICT")
        self.assertEqual(self.state.calls,2)  # 開機 OFF 與一次手動 ON
        self.tick(300,lit=True)
        self.assertFalse(self.state.on)

    def test_manual_off_auto_and_sequence(self):
        self.start()
        self.tick(1,self.command("OFF"))
        for t, p in enumerate([self.command("ON",6),self.command("ON",8)],2):
            self.assertEqual(self.tick(t,p)[0]["result"],"REJECTED")
        self.assertEqual(self.tick(4,self.command("AUTO",9))[0]["mode"],"AUTO")
        self.assertEqual(self.tick(5,self.command("ON",10))[0]["lamp_command"],"ON")

    def test_bad_commands(self):
        self.start()
        c = self.command()
        for t,p in enumerate([Packet("guava/esp01/command",c.raw),self.command(target_boot_id="old"),
            self.command(boot_id="old"),self.command(site_id="other"), Packet(c.topic,c.raw,0),
            Packet(c.topic,b"x"*1025,1),Packet(c.topic,b"{",1), Packet(c.topic,b'{"x":1,"x":2}',1)],1):
            self.assertFalse(self.tick(t,p))
            self.assertTrue(self.session.error)
        for t,(p,why) in enumerate([(Packet(c.topic,c.raw,qos=1,retain=True),"RETAINED"),
                                    (self.command(lease_until=iso(EPOCH+901)),"LEASE"),
                                    (self.command(n=8,now=EPOCH-60),"STALE"),
                                    (self.command(n=9,now=EPOCH+60),"STALE")],10):
            self.assertEqual(self.tick(t,p)[0]["reason"],why)
        self.assertEqual(self.state.calls,1)  # 僅開機 OFF
        self.assertRaises(ValueError,Session,dict(SIM,data_source="measured"))

    def test_day_and_no_time(self):
        self.assertEqual(self.tick(0,self.command())[0]["reason"],"NO_CLOCK")
        m = schedule()
        m["timestamp"] = m["updated_at"]
        noon = KEY+43200
        self.tick(1,incoming(m),noon)
        self.assertEqual(self.tick(2,self.command(n=8,now=noon))[0]["reason"],"CONTROL_GUARD")
        self.assertEqual(self.state.calls,1)  # 僅開機 OFF

    def test_failed_action_replays_last_result(self):
        self.start()
        self.tick(1,self.command())
        failed, = self.tick(5)
        self.assertEqual(failed["result"],"FAILED")
        self.assertEqual(self.tick(6,self.command()),[failed])
        self.assertFalse(self.state.on)

    def test_disconnect_resend_recover(self):
        self.start()
        self.tick(1,failed=True,confirm=False)
        unconfirmed = self.batch[:2]
        self.assertEqual(self.state.strategy,"S0")
        self.tick(2,self.command("OFF"),online=False,lit=True,failed=True)
        self.assertFalse(self.messages)
        self.assertTrue(self.state.on)
        self.tick(3,lit=True)
        self.assertEqual(self.batch[:2],unconfirmed)
        self.assertFalse(self.session.commands)
        self.tick(4,lit=True)
        self.tick(5,lit=True)
        for kind in ("OFFLINE","AMBIENT_FAULT"):
            rows = [m for m in self.log if m.get("event_type")==kind]
            self.assertEqual(rows[0]["event_id"],rows[-1]["event_id"])
            self.assertEqual(rows[-1]["phase"],"RECOVERED")
        self.assertFalse(self.session.active)

    def test_s0_without_cwa_blocked_and_outbox_limit(self):
        m = schedule()
        m["days"][2].update(cwa_valid=False,cwa_source=None,cwa_sunset=None,cwa_sunrise=None,
                            rise_diff_min=None,set_diff_min=None)
        self.session.capacity = 128
        self.tick(0,incoming(m),EPOCH,failed=True)
        self.assertEqual((self.state.on,self.state.strategy),(0,"BLOCKED"))
        self.assertEqual(self.messages[0]["error"],"OUTBOX_GAP")
        self.assertTrue(self.session.losses)

    def test_invalid_update_keeps_previous(self):
        self.start()
        m = schedule(4)
        m["days"][1]["date"] = "2026-12-25"
        self.tick(1,incoming(m),failed=True)
        self.assertEqual((self.state.strategy,self.state.version),("S0",3))
        self.assertTrue(self.session.error)

    def test_untimed_fault_needs_reconciliation(self):
        self.tick(0)
        self.assertTrue(self.session.active)
        self.tick(1,incoming(schedule()),EPOCH)
        self.assertFalse(self.session.active)
        self.assertTrue(self.session.unresolved)
        self.assertEqual(self.messages[-2]["error"],"RECONCILE")
        self.assertNotIn("RECOVERED",[m.get("phase") for m in self.log])

    def test_rejected_before_sync_never_executes_later(self):
        rejected, = self.tick(0,self.command())
        self.tick(1,incoming(schedule()),EPOCH)
        self.assertEqual(self.tick(2,self.command()),[rejected])
        self.assertEqual(self.state.calls,1)  # 僅開機 OFF

    def test_numeric_range_preserves_runner(self):
        self.start()
        for t,m in enumerate([schedule(2**63),schedule(4)],1):
            if t==2:
                m["threshold"]["valid_max"] = 10**100
            self.tick(t,incoming(m))
            self.assertEqual((self.session.error,self.state.version),("numeric_range",3))
        self.assertEqual(self.tick(3,self.command())[0]["result"],"ACCEPTED")
