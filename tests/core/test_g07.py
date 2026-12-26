"""G07 手動命令與光照健康同輪裁決，經過 C++、Mock 及 MQTT v1.1。"""
import unittest

import test_mqtt as m
from test_p1 import events


class ManualGuardTests(unittest.TestCase):
    def setUp(self):
        self.d = m.MqttTests()
        self.addCleanup(self.d.doCleanups)
        self.d.setUp()
        self.d.start()

    def assert_guard(self, ack):
        self.assertEqual((ack["result"], ack["reason"]), ("REJECTED", "CONTROL_GUARD"))

    def test_g07_suspect_reject_replay_then_new_id(self):
        d = self.d
        cmd = d.command()
        ack, = d.tick(1, cmd, ambient=0)
        self.assertEqual(d.messages[-1]["ambient_health"], "SUSPECT")
        self.assert_guard(ack)
        self.assertEqual((d.state.on, d.state.manual, d.state.calls), (0, 0, 1))
        d.tick(2)
        self.assertEqual(d.tick(3, cmd), [ack])
        self.assertFalse(events(d, "LAMP_ON"))
        new, = d.tick(4, d.command(n=8))
        self.assertEqual((new["result"], d.state.manual, d.state.on), ("ACCEPTED", 1, 1))

    def test_g07_no_extension_during_hold(self):
        d = self.d
        d.tick(1, d.command(lease_until=m.iso(m.EPOCH+4)))
        ack, = d.tick(2, d.command(n=8), lit=True, ambient=0)
        self.assert_guard(ack)
        d.tick(3, lit=True, ambient=0)
        self.assertEqual((d.state.on, d.state.manual), (1, 1))
        d.tick(4, lit=True, ambient=0)
        self.assertEqual((d.state.on, d.state.manual, d.state.strategy), (0, 0, "HOLD"))

    def test_g07_suspect_timeout_hands_over_without_switching(self):
        d = self.d
        d.tick(1, d.command())
        d.tick(2, lit=True, ambient=0)
        end = 2 + m.SIM["max_gap_s"]
        d.tick(end-1, lit=True, ambient=0)
        self.assertEqual((d.state.on, d.state.manual), (1, 1))
        d.tick(end, lit=True, ambient=0)
        self.assertEqual((d.state.on, d.state.manual, d.state.strategy, d.state.calls),
                         (1, 0, "S0", 2))

    def test_g07_failed_and_recovering_never_claim_s0(self):
        d = self.d
        for t in range(1, 1 + m.SIM["recovery_samples"]):
            ack, = d.tick(t, d.command(n=10+t), failed=t == 1, lit=t > 1)
            with self.subTest(t=t):
                self.assert_guard(ack)
                self.assertEqual((ack["mode"], d.state.strategy, d.state.on), ("AUTO", "S0", 1))
                if t > 1:
                    self.assertEqual(d.messages[-1]["ambient_health"], "RECOVERING")
        self.assertIsNone(events(d, "LAMP_ON")[0]["command_id"])
        d.tick(1 + m.SIM["recovery_samples"], lit=True)
        self.assertEqual((d.state.strategy, d.state.manual), ("NORMAL", 0))

    def test_g07_off_and_auto_while_suspect(self):
        d = self.d
        d.tick(1, d.command())
        off, = d.tick(2, d.command("OFF", 8), lit=True, ambient=0)
        self.assertEqual((off["result"], d.state.on, d.state.manual), ("ACCEPTED", 0, 1))
        auto, = d.tick(3, d.command("AUTO", 9), ambient=0)
        self.assertEqual((auto["result"], d.state.on, d.state.manual), ("ACCEPTED", 0, 0))

    def test_g07_failure_cancels_manual_without_official_pair(self):
        d = self.d
        missing = m.schedule(4)
        missing["days"][2].update(cwa_valid=False, cwa_source=None, cwa_sunset=None,
                                  cwa_sunrise=None, rise_diff_min=None, set_diff_min=None)
        d.tick(1, m.incoming(missing, retain=True))
        self.assertTrue(d.state.accepted)
        d.tick(2, d.command())
        self.assertEqual(d.state.on, 1)
        d.tick(3, lit=True, failed=True)
        self.assertEqual((d.state.on, d.state.manual, d.state.strategy), (0, 0, "BLOCKED"))
