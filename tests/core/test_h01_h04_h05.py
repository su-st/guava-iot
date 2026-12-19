"""第四次審查。共用 C++ Mock、MQTT v1.1 接收器與 LINE 模擬策略。"""
import json
import unittest

import test_mqtt as m
from test_p1 import events, notices


class ReviewFourTests(unittest.TestCase):
    def setUp(self):
        self.d = m.MqttTests()
        self.addCleanup(self.d.doCleanups)
        self.d.setUp()

    def reverse(self):
        d = self.d
        d.start()
        d.tick(1, d.command())
        d.tick(2, d.command("OFF", 8), lit=True)
        self.assertEqual(d.messages[-1]["lamp_command"], "OFF")
        d.tick(3)

    def test_h01_conflict_then_same_revision(self):
        self.reverse()
        d = self.d
        for kind, opposite in (("LAMP_ON", "OFF"), ("LAMP_OFF", "ON")):
            request, real = events(d, kind)
            for key, value in (("lamp_feedback", opposite), ("lamp_feedback", "UNKNOWN"),
                               ("lamp_feedback", "PENDING"), ("lamp_command", opposite),
                               ("command_id", "other"), ("command_id", None)):
                with self.subTest(kind=kind, field=key, value=value):
                    bad = dict(real, seq=99, **{key: value})
                    rx = m.SimulationHost()
                    rx.cfg.update(d.rx.cfg)
                    rx.consume(m.incoming(request), m.START)
                    packet = m.incoming(bad)
                    m.Receiver(rx.cfg).accept(packet.raw, packet.topic, m.START)
                    self.assertIsNone(rx.consume(packet, m.START))
                    self.assertEqual(rx.events[real["event_id"]], request)
                    self.assertEqual(rx.event_conflicts, [(real["event_id"], 2, key)])
                    with self.assertRaisesRegex(ValueError, key):
                        rx.accept(packet.raw, packet.topic, m.START, packet.retain)
                    self.assertEqual(rx.consume(m.incoming(real), m.START), real)
                    self.assertFalse(rx.revision_gaps or rx.stale_revisions)

    def test_h01_first_seen_confirmation(self):
        self.reverse()
        for kind in ("LAMP_ON", "LAMP_OFF"):
            _, real = events(self.d, kind)
            with self.subTest(kind=kind):
                rx = m.SimulationHost()
                rx.cfg.update(self.d.rx.cfg)
                self.assertIsNone(rx.consume(m.incoming(dict(real, lamp_feedback="UNKNOWN")), m.START))
                self.assertFalse(rx.events or rx.revision_gaps)
                self.assertEqual(rx.consume(m.incoming(real), m.START), real)
                self.assertEqual(rx.revision_gaps, [(real["event_id"], 1, 1)])

    def test_h01_notification_keeps_original_command(self):
        self.reverse()
        request, real = events(self.d, "LAMP_ON")
        bad = dict(real, command_id="other")
        jobs = notices(self.d, [request, bad, real])
        self.assertEqual([j["command_id"] for j in jobs], [request["command_id"]])

    def test_h04_confirmation_is_event_snapshot(self):
        self.reverse()
        d = self.d
        jobs = notices(d, events(d))
        self.assertEqual(len(jobs), 2)
        for job, target in zip(jobs, ("ON", "OFF")):
            _, real = events(d, "LAMP_" + target)
            self.assertEqual((job["command_id"], job["event_time"]),
                             (real["command_id"], real["timestamp"]))
            text = json.loads(job["body"])["messages"][0]["text"]
            self.assertNotIn("目前燈具命令", text)
            self.assertIn("本事件命令 " + target, text)
            self.assertIn("確認時回饋 " + target, text)

    def missing_official(self):
        d = self.d
        d.start()
        missing = m.schedule(4)
        missing["days"][2].update(cwa_valid=False, cwa_source=None, cwa_sunset=None,
                                  cwa_sunrise=None, rise_diff_min=None, set_diff_min=None)
        d.tick(1, m.incoming(missing, retain=True), failed=True)
        self.assertEqual((d.state.strategy, d.state.on), ("BLOCKED", 0))

    def test_h05_off_survives_restore_and_retry(self):
        self.missing_official()
        d = self.d
        cmd = d.command("OFF", lease_until=m.iso(m.EPOCH+7))
        ack, = d.tick(2, cmd, failed=True)
        self.assertEqual((ack["result"], ack["mode"], d.state.strategy),
                         ("ACCEPTED", "MANUAL", "BLOCKED"))
        self.assertFalse(d.messages[-1]["schedule_valid"])
        d.tick(3, m.incoming(m.schedule(5)), failed=True)
        self.assertEqual(d.tick(4, cmd, failed=True), [ack])
        d.tick(6, failed=True)
        self.assertEqual((d.state.on, d.state.calls, d.state.strategy), (0, 1, "MANUAL"))
        d.tick(7, failed=True)
        self.assertEqual((d.state.on, d.state.strategy), (1, "S0"))

    def test_h05_restart_and_auto(self):
        self.missing_official()
        d = self.d
        d.tick(2, d.command("OFF"), failed=True)
        d.restart()
        d.tick(0, failed=True, online=False)
        d.tick(1, m.incoming(m.schedule(5)), sync=m.EPOCH+4, failed=True)
        self.assertEqual((d.state.manual, d.state.on), (1, 0))
        ack, = d.tick(2, d.command("AUTO", 8), failed=True)
        self.assertEqual((ack["result"], d.state.strategy, d.state.on), ("ACCEPTED", "S0", 1))

    def test_h05_missing_entire_schedule_and_expiry(self):
        d = self.d
        d.tick(0, sync=m.EPOCH)
        ack, = d.tick(1, d.command("OFF", lease_until=m.iso(m.EPOCH+3)))
        self.assertEqual((ack["result"], d.state.manual, d.state.on), ("ACCEPTED", 1, 0))
        d.tick(3)
        self.assertEqual((d.state.manual, d.state.strategy, d.state.on), (0, "BLOCKED", 0))

    def test_h05_safety_guards(self):
        d = self.d
        for t, cmd in enumerate((d.command("OFF"), d.command("ON", 8),
                                 d.command("OFF", 9, expires_at=m.iso(m.EPOCH+1)),
                                 d.command("OFF", 10, lease_until=m.iso(m.EPOCH+901)))):
            ack, = d.tick(t, cmd, sync=m.EPOCH+1 if t == 1 else 0)
            self.assertEqual((ack["result"], d.state.manual, d.state.on), ("REJECTED", 0, 0))

    def test_h05_write_failure_not_accepted(self):
        self.missing_official()
        d = self.d
        (d.directory/"guard.bin.tmp").mkdir()
        ack, = d.tick(2, d.command("OFF"), failed=True)
        self.assertEqual((ack["result"], d.state.manual, d.state.on), ("REJECTED", 0, 0))
        self.assertIn("GUARD_WRITE_FAILED", [x.get("decision_reason") for x in d.messages])
