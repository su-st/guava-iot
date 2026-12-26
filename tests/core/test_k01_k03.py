"""第六次審查：命令傳輸資訊、環境光同時戳衝突與 QoS 隔離。"""
from dataclasses import replace
import unittest

import test_mqtt as m
from test_monitor import row, run


class PacketGuardTests(unittest.TestCase):
    def device(self):
        d = m.MqttTests()
        self.addCleanup(d.doCleanups)
        d.setUp()
        d.start()
        return d

    def test_k01_omitted_flag_cannot_release_off(self):
        d = self.device()
        d.tick(1, d.command("OFF"), failed=True)
        auto = d.command("AUTO", 8)
        ack, = d.tick(2, m.Packet(auto.topic, auto.raw, qos=1), failed=True)
        self.assertEqual((ack["result"], d.state.manual, d.state.on), ("REJECTED", 1, 0))
        self.assertEqual(d.session.rx.seq, 7)
        ack, = d.tick(3, auto, failed=True)
        self.assertEqual((ack["result"], d.state.strategy, d.state.on), ("ACCEPTED", "S0", 1))

    def test_k01_only_explicit_false_can_actuate(self):
        for flag in (None, 0, "", "false", True):
            with self.subTest(flag=flag):
                d = self.device()
                cmd = d.command()
                ack, = d.tick(1, replace(cmd, retain=flag))
                self.assertEqual((ack["result"], d.state.calls, d.session.rx.seq), ("REJECTED", 1, -1))
                self.assertFalse(d.session.commands)
                good, = d.tick(2, cmd)
                self.assertEqual((good["result"], d.state.on), ("ACCEPTED", 1))

    def test_k01_bad_off_does_not_extend_or_replace_ack(self):
        d = self.device()
        cmd = d.command("OFF", lease_until=m.iso(m.EPOCH+5))
        original, = d.tick(1, cmd, failed=True)
        for t, packet in ((2, cmd), (3, d.command("OFF", 8))):
            rejected, = d.tick(t, replace(packet, retain=0), failed=True)
            self.assertEqual(rejected["result"], "REJECTED")
        self.assertEqual(d.tick(4, cmd, failed=True), [original])
        d.tick(5, failed=True)
        self.assertEqual((d.state.strategy, d.state.on), ("S0", 1))

    def test_k02_same_stamp_cannot_enable_on(self):
        d = self.device()
        d.tick(1, ambient=0)
        ack, = d.tick(1, d.command(), ambient=3000)
        self.assertEqual((ack["result"], d.state.on, d.messages[-1]["ambient_health"]),
                         ("REJECTED", 0, "SUSPECT"))
        fresh, = d.tick(2, d.command(n=8), ambient=3000)
        self.assertEqual((fresh["result"], d.state.on), ("ACCEPTED", 1))

    def test_k02_same_stamp_cannot_renew_on(self):
        d = self.device()
        d.tick(1, d.command(lease_until=m.iso(m.EPOCH+4)))
        d.tick(2, lit=True, ambient=0)
        ack, = d.tick(2, d.command(n=8), lit=True, ambient=3000)
        self.assertEqual((ack["result"], d.state.on), ("REJECTED", 1))
        d.tick(4, lit=True, ambient=0)
        self.assertEqual((d.state.manual, d.state.on), (0, 0))

    def test_k03_command_and_schedule_qos(self):
        for qos in (True, 1.0, False, 0, 2, "1", None):
            with self.subTest(qos=qos):
                d = self.device()
                self.assertFalse(d.tick(1, replace(d.command(), qos=qos)))
                self.assertEqual((d.session.error, d.session.rx.seq, d.state.calls), ("qos", -1, 1))
        d = self.device()
        cmd = d.command()
        update = m.incoming(m.schedule(4), retain=True)
        d.tick(8, replace(update, qos=True))
        self.assertEqual((d.state.version, d.session.error), (3, "qos"))
        d.tick(9, update)
        self.assertEqual(d.state.version, 4)
        ack, = d.tick(10, cmd)
        self.assertEqual(ack["result"], "ACCEPTED")

    def test_k03_omitted_qos_is_unknown(self):
        d = self.device()
        cmd = d.command()
        self.assertFalse(d.tick(1, m.Packet(cmd.topic, cmd.raw, retain=False)))
        self.assertEqual((d.session.error, d.state.on), ("qos", 0))
        ack, = d.tick(2, cmd)
        self.assertEqual(ack["result"], "ACCEPTED")

    def test_k03_event_quarantine_and_valid_retry(self):
        event = m.load(m.BASE/"examples/valid/event.json")
        for qos in (0, 2, True, 1.0, "1", None):
            with self.subTest(qos=qos):
                rx = m.SimulationHost()
                rx.cfg.update(m.SIM)
                packet = m.incoming(event, qos=qos)
                self.assertIsNone(rx.consume(packet, m.START))
                self.assertFalse(rx.events or rx.revision_gaps or rx.stale_revisions)
                self.assertEqual(rx.qos_incidents[-1], (qos, event))
                live = replace(packet, qos=1)
                self.assertEqual(rx.consume(live, m.START), event)
                self.assertIsNone(rx.consume(live, m.START))

    def test_k03_event_diagnostic_checks_source(self):
        rx = m.SimulationHost()
        rx.cfg.update(m.SIM)
        event = m.load(m.BASE/"examples/valid/event.json")
        with self.assertRaisesRegex(ValueError, "boot"):
            rx.consume(m.incoming(dict(event, boot_id="other"), qos=0), m.START)
        self.assertIsNone(rx.consume(m.incoming(event, qos=0, retain=True), m.START))
        self.assertFalse(rx.events)


class AmbientOrderTests(unittest.TestCase):
    def test_k02_original_observation_deadline(self):
        states, events = run([row(0), row(1, health="SUSPECT"), row(2, stamp=1000),
                              row(3, health="SUSPECT"), row(6, health="SUSPECT")])
        self.assertEqual([s[2] for s in states], ["NORMAL", "HOLD", "HOLD", "HOLD", "S0"])
        self.assertEqual(sum(e["event_type"] == "AMBIENT_FAULT" for e in events), 1)

    def test_k02_same_adc_repeat_and_conflict(self):
        states, _ = run([row(0), row(1, stamp=0), row(2, x=3000, stamp=0),
                         row(3, stamp=0), row(4)])
        self.assertEqual([s[2] for s in states], ["NORMAL", "NORMAL", "HOLD", "HOLD", "NORMAL"])

    def test_k02_diagnosed_failure_still_wins(self):
        states, _ = run([row(0, health="SUSPECT"), row(1, stamp=0, health="INVALID"),
                         row(2, stamp=0, feedback="ON"), row(3, feedback="ON"),
                         row(4, feedback="ON"), row(5, feedback="ON")])
        self.assertEqual([s[2] for s in states], ["HOLD", "S0", "S0", "S0", "S0", "NORMAL"])
