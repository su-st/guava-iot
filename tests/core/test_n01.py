"""N01：待送空間釋出後，仍在案的故障不應等到再次斷線。"""
import unittest

import test_mqtt as m
from test_p1 import events, notices


class BacklogTests(unittest.TestCase):
    def congest(self, rounds, confirm=False):
        d = m.MqttTests()
        self.addCleanup(d.doCleanups)
        d.setUp()
        d.start()
        self.assertEqual(d.session.capacity, 8192)
        for j in range(rounds):
            d.tick(2*j+1, online=False)
            d.tick(2*j+2, confirm=confirm)
        return d

    def timeout(self, rounds, confirm=False):
        d = self.congest(rounds, confirm)
        t = 2*rounds+1
        d.tick(t, d.command(now=m.EPOCH+t), confirm=confirm)
        d.tick(t+4, confirm=confirm)
        self.assertEqual((d.state.on, d.state.strategy, d.state.calls), (0, "BLOCKED", 3))
        return d, t+4

    def drain(self, session):
        sent = list(session.sent)
        for seq in sent:
            session.puback(seq)
        self.assertFalse(session.pending)
        return sent

    def test_n01_release_without_reconnect(self):
        for rounds in (2, 3, 4, 5):
            with self.subTest(rounds=rounds):
                d, t = self.timeout(rounds)
                s = d.session
                fault, = [e for e in s.active.values() if e["event_type"] == "LAMP_FAULT"]
                self.assertEqual(bool(events(d, "LAMP_FAULT")), rounds < 4)
                self.assertLessEqual(sum(len(p.raw) for p in s.pending.values()), s.capacity)
                gaps = s.losses
                self.drain(s)
                d.tick(t+1)
                self.assertFalse(s.reconnected)
                self.assertEqual(events(d, "LAMP_FAULT"), [fault])
                d.tick(t+12)
                self.assertEqual(events(d, "LAMP_FAULT"), [fault])
                self.assertEqual((s.losses, d.state.on, d.state.calls), (gaps, 0, 3))
                if gaps:
                    self.assertEqual(d.messages[-2]["error"], "OUTBOX_GAP")
                self.assertEqual(sum(j["level"] == "CRITICAL" for j in notices(d, events(d))), 1)

    def test_n01_normal_puback(self):
        d, t = self.timeout(5, confirm=True)
        d.tick(t+1)
        d.tick(t+12)
        self.assertEqual((len(events(d, "LAMP_FAULT")), d.session.losses, d.state.calls), (1, 0, 3))

    def test_n01_priority_retry_and_late_puback(self):
        d, t = self.timeout(4)
        s = d.session
        history = dict(s.pending)
        fault, = [e for e in s.active.values() if e["event_type"] == "LAMP_FAULT"]
        # 只釋出一包，足以補燈具故障，但放不下同輪的關燈確認。
        seq = max(history, key=lambda k: len(history[k].raw))
        s.puback(seq)
        del history[seq]
        d.tick(t+1, confirm=False)
        self.assertEqual(events(d, "LAMP_FAULT"), [fault])
        self.assertEqual(s.pending, {**history, fault["seq"]: s.packet(fault)})
        self.assertLessEqual(sum(len(p.raw) for p in s.pending.values()), s.capacity)
        s.puback(seq)
        for old in history:
            s.puback(old)
        self.assertIn(fault["seq"], s.pending)
        d.tick(t+1+s.retry_s)
        self.assertEqual(events(d, "LAMP_FAULT"), [fault, fault])
        self.assertFalse(s.pending)
        self.assertEqual(len(notices(d, events(d, "LAMP_FAULT"))), 1)
        self.assertEqual(d.state.calls, 3)

    def test_n01_recovered_before_space_returns(self):
        d = self.congest(5)
        d.tick(11, failed=True, confirm=False)
        self.assertFalse(events(d, "AMBIENT_FAULT"))
        d.tick(12, lit=True, confirm=False)
        d.tick(13, lit=True, confirm=False)
        self.drain(d.session)
        d.tick(14, lit=True)
        d.tick(15, lit=True)
        rows = events(d, "AMBIENT_FAULT")
        self.assertEqual([e["phase"] for e in rows], ["RECOVERED"])
        self.assertEqual(d.messages[-2]["error"], "OUTBOX_GAP")
        self.assertFalse(notices(d, rows))

    def test_n01_sustained_then_recovered(self):
        d = self.congest(5)
        d.tick(11, failed=True, confirm=False)
        d.tick(12, failed=True, lit=True, confirm=False)
        gaps = d.session.losses
        for t in range(13, 19):
            d.tick(t, failed=True, lit=True, confirm=False)
        self.assertEqual(d.session.losses, gaps)
        self.drain(d.session)
        d.tick(19, failed=True, lit=True)
        for t in (20, 21, 22):
            d.tick(t, lit=True)
        rows = events(d, "AMBIENT_FAULT")
        self.assertEqual([e["phase"] for e in rows], ["DEGRADED", "RECOVERED"])
        self.assertEqual(rows[0]["event_id"], rows[1]["event_id"])
        self.assertEqual([j["level"] for j in notices(d, rows*2)], ["WARNING", "RECOVERY"])

    def test_n01_latest_strategy_only(self):
        d = self.congest(5)
        off = d.command("OFF", now=m.EPOCH+11, lease_until=m.iso(m.EPOCH+12))
        d.tick(11, off, failed=True, confirm=False)
        self.assertEqual(d.state.strategy, "MANUAL")
        self.assertFalse(events(d, "AMBIENT_FAULT"))
        self.drain(d.session)
        d.tick(12, failed=True)
        d.tick(13, failed=True, lit=True)
        rows = events(d, "AMBIENT_FAULT")
        self.assertEqual([(e["control_strategy"], e["revision"]) for e in rows], [("S0", 2)])
        self.assertEqual(d.state.calls, 2)
