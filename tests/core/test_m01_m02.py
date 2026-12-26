"""第八次審查：無 PUBACK 的待送壓力與同輪多重故障。"""
from itertools import permutations
from dataclasses import replace
import json
import unittest

import test_mqtt as m
from test_p1 import events, notices


class DeliveryTests(unittest.TestCase):
    def device(self):
        d = m.MqttTests()
        self.addCleanup(d.doCleanups)
        d.setUp()
        return d

    def test_m01_renewal_pressure(self):
        for capacity in (8192, 16384):
            for count in (14, 17, 19):
                with self.subTest(capacity=capacity, count=count):
                    d = self.device()
                    d.start()
                    s = d.session
                    s.capacity = capacity
                    commands, old = [], []
                    for j in range(count):
                        t = 1 + 3*j//count
                        cmd = d.command(n=7+j, now=m.EPOCH+t)
                        commands.append(cmd)
                        ack, = d.tick(t, cmd, confirm=False)
                        self.assertEqual(ack["result"], "ACCEPTED")
                        old.append(ack["seq"])
                    self.assertEqual(s.losses, 0)
                    acks = d.tick(5, confirm=False)
                    self.assertEqual((d.state.on, d.state.strategy, d.state.calls), (0, "BLOCKED", 3))
                    self.assertEqual([(e["event_type"], e["phase"]) for e in events(d)], [
                        ("LAMP_ON", "REQUESTED"), ("LAMP_ON", "FAILED"),
                        ("LAMP_FAULT", "FAILED"), ("LAMP_OFF", "REQUESTED")])
                    self.assertEqual(len(notices(d, events(d))), 1)
                    self.assertLessEqual(sum(len(p.raw) for p in s.pending.values()), capacity)
                    self.assertTrue(all(a["result"] == "FAILED" for a in acks))
                    self.assertEqual(s.losses, count-len(acks))
                    if capacity == 16384 or count == 14:
                        self.assertEqual(s.losses, 0)
                    else:
                        self.assertEqual(d.messages[-2]["error"], "OUTBOX_GAP")
                    pending = dict(s.pending)
                    for seq in old:
                        s.puback(seq)
                    self.assertEqual(s.pending, pending)
                    self.assertFalse(set(old).intersection(pending))
                    losses = s.losses
                    d.tick(6, online=False)
                    d.tick(7)
                    replayed = {x["seq"]: x for x in d.messages}
                    displaced = pending.keys() - replayed.keys()
                    self.assertEqual(s.losses-losses, len(displaced))
                    if capacity == 16384:
                        self.assertFalse(displaced)
                    else:
                        self.assertEqual(d.messages[-2]["error"], "OUTBOX_GAP")
                    for seq, packet in pending.items():
                        original = json.loads(packet.raw)
                        if seq in displaced:
                            self.assertEqual(original["kind"], "ack")
                            self.assertEqual(s.commands[original["command_id"]][1], original)
                        else:
                            self.assertEqual(replayed[seq], original)
                    self.assertCountEqual([(e["event_type"], e["phase"]) for e in d.messages
                                           if e["kind"] == "event" and e["seq"] not in pending],
                                          [("LAMP_OFF", "CONFIRMED"), ("OFFLINE", "DEGRADED"),
                                           ("OFFLINE", "RECOVERED")])
                    self.assertLessEqual(sum(len(p.raw) for p in d.batch
                                             if json.loads(p.raw)["kind"] in ("event", "ack")), capacity)
                    self.assertEqual(len([j for j in notices(d, events(d)) if j["level"] == "CRITICAL"]), 1)
                    for cmd in reversed(commands):
                        final, = d.tick(8, cmd)
                        self.assertEqual(final["command_id"], json.loads(cmd.raw)["command_id"])
                        self.assertEqual((final["result"], final["reason"]), ("FAILED", "FEEDBACK_MISMATCH"))
                    self.assertEqual(d.state.calls, 3)

    def test_m01_unrelated_ack_pressure(self):
        d = self.device()
        d.start()
        cmds = [d.command("AUTO", n=7+j) for j in range(19)]
        for cmd in cmds:
            d.tick(1, cmd, confirm=False)
        d.tick(2, d.command(n=26), confirm=False)
        d.tick(6, confirm=False)
        self.assertEqual([e["event_type"] for e in events(d)],
                         ["LAMP_ON", "LAMP_ON", "LAMP_FAULT", "LAMP_OFF"])
        self.assertEqual(d.messages[-2]["error"], "OUTBOX_GAP")
        self.assertLessEqual(sum(len(p.raw) for p in d.session.pending.values()), d.session.capacity)
        for seq in list(d.session.sent):
            d.session.puback(seq)
        for cmd in cmds:
            self.assertEqual(d.tick(7, cmd)[0]["result"], "ACCEPTED")
        self.assertEqual(d.state.calls, 3)

    def test_m01_rejection_burst_does_not_hide_fault(self):
        d = self.device()
        d.start()
        for n in range(19):
            ack, = d.tick(1, replace(d.command(n=n), retain=True), confirm=False)
            self.assertEqual(ack["result"], "REJECTED")
        self.assertFalse(d.session.commands)
        d.tick(2, d.command(n=26), confirm=False)
        d.tick(6, confirm=False)
        self.assertEqual([e["event_type"] for e in events(d)],
                         ["LAMP_ON", "LAMP_ON", "LAMP_FAULT", "LAMP_OFF"])
        self.assertEqual(d.messages[-2]["error"], "OUTBOX_GAP")
        self.assertEqual((d.state.on, d.state.calls), (0, 3))

    def test_m02_simultaneous_and_redelivery(self):
        for manual in (False, True):
            d = self.device()
            if manual:
                d.start()
                d.tick(1, d.command())
                d.tick(5, failed=True)
            else:
                d.tick(0, m.incoming(m.schedule()), m.EPOCH, ambient=1000)
                d.tick(60, ambient=1000)
                d.tick(120, ambient=1000)
                d.tick(124, failed=True)
            rows = [e for e in events(d) if e["phase"] != "REQUESTED"]
            self.assertCountEqual([e["event_type"] for e in rows],
                                  ["LAMP_ON", "AMBIENT_FAULT", "LAMP_FAULT"])
            for order in permutations(rows):
                with self.subTest(manual=manual, order=[e["seq"] for e in order]):
                    jobs = notices(d, order+order)
                    self.assertEqual([j["level"] for j in jobs], ["CRITICAL", "CRITICAL"])
                    self.assertEqual(sum(j["event_type"] == "AMBIENT_FAULT" for j in jobs), 1)
            self.assertEqual((d.state.strategy, d.state.on, d.state.calls), ("BLOCKED", 0, 3))
