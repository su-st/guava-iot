"""第七次審查：待確認續租、失敗對帳及候選 B 的採樣一致性。"""
import unittest

import test_mqtt as m
import test_planner as p
from test_p1 import events, notices


class ActionTests(unittest.TestCase):
    def setUp(self):
        d = self.d = m.MqttTests()
        self.addCleanup(d.doCleanups)
        d.setUp()
        d.start()
        self.cmd = [d.command(n=6+t, now=m.EPOCH+t) for t in (1, 2, 3)]
        for t, cmd in enumerate(self.cmd[:2], 1):
            ack, = d.tick(t, cmd)
            self.assertEqual(ack["result"], "ACCEPTED")
        self.assertEqual(d.state.calls, 2)

    def test_l01_timeout_and_replay(self):
        d = self.d
        d.tick(3, self.cmd[2], confirm=False)
        d.tick(4)
        failed = d.tick(5)
        self.assertEqual((d.state.on, d.state.strategy, d.state.calls), (0, "BLOCKED", 3))
        by_id = {a["command_id"]: a for a in failed}
        self.assertCountEqual([a["command_id"] for a in failed], ["c7", "c8", "c9"])
        self.assertEqual([j["level"] for j in notices(d, events(d))], ["CRITICAL"])
        for t, (identifier, cmd) in enumerate(zip(("c9", "c8", "c7"), reversed(self.cmd)), 6):
            ack, = d.tick(t, cmd)
            self.assertEqual(ack, by_id[identifier])
            self.assertEqual((ack["result"], ack["reason"], ack["lamp_command"]),
                             ("FAILED", "FEEDBACK_MISMATCH", "OFF"))
        self.assertFalse(d.tick(14))
        self.assertEqual(d.state.calls, 3)

    def test_l01_superseded_excludes_opposite(self):
        d = self.d
        off = d.command("OFF", 9)
        acks = d.tick(3, off)
        self.assertCountEqual([(a["command_id"], a["reason"]) for a in acks],
                              [("c7", "SUPERSEDED"), ("c8", "SUPERSEDED"), ("c9", "CORE_ACCEPTED")])
        self.assertEqual(d.tick(4, self.cmd[1])[0]["result"], "FAILED")
        self.assertEqual(d.tick(5, off)[0]["result"], "ACCEPTED")
        self.assertEqual((d.state.calls, d.state.on), (3, 0))

    def test_l01_confirm_then_stable_renewal(self):
        d = self.d
        d.tick(3, lit=True)
        stable = d.command(n=9, now=m.EPOCH+4)
        d.tick(4, stable, lit=True)
        self.assertEqual([e["phase"] for e in events(d, "LAMP_ON")], ["REQUESTED", "CONFIRMED"])
        self.assertEqual(d.state.calls, 2)
        d.tick(5, d.command("OFF", 10), lit=True)
        for t, cmd in enumerate([*self.cmd[:2], stable], 6):
            self.assertEqual(d.tick(t, cmd)[0]["result"], "ACCEPTED")
        self.assertEqual((d.state.calls, d.state.on), (3, 0))


class CandidateTests(unittest.TestCase):
    def play(self, sample, stamp=60):
        runner = p.PlannerTests()
        self.addCleanup(runner.doCleanups)
        runner.setUp()
        rows = runner.play(p.tick(0, p.EPOCH, p.schedule(offset=1)), p.tick(60),
                           p.tick(stamp), p.tick(stamp, b=sample), p.tick(stamp),
                           p.tick(120), p.tick(180), p.tick(240), p.tick(300))
        self.assertTrue(all((s.strategy, s.on, s.calls, s.s1) == ("NORMAL", 0, 1, "ON")
                            for s in rows))
        return rows

    def test_l03_identical_repeat(self):
        self.assertEqual(self.play(1000)[5].s2, "ON")

    def test_l03_conflict_restarts_window(self):
        for x in (3000, 1100):
            with self.subTest(x=x):
                rows = self.play(x)
                self.assertFalse(rows[3].a2 or rows[4].a2)
                self.assertEqual([s.s2 for s in rows[5:8]], ["OFF", "OFF", "ON"])

    def test_l03_conflict_on_confirmation_sample(self):
        rows = self.play(3000, 120)
        self.assertEqual(rows[2].s2, "ON")
        self.assertFalse(rows[3].a2 or rows[5].a2)
        self.assertEqual([s.s2 for s in rows[6:]], ["OFF", "OFF", "ON"])
