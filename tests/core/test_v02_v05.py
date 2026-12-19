"""第二次審查 V02～V05，沿用真實 C++ runner、v1.1 接收器及通知策略。"""
import json
import unittest

import test_mqtt as m
from test_p1 import events, notices


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.d = m.MqttTests()
        self.addCleanup(self.d.doCleanups)
        self.d.setUp()

    def test_v02_restored_fault(self):
        d = self.d
        d.start()
        d.tick(1,failed=True)
        original, = events(d,"AMBIENT_FAULT")
        d.restart()
        d.tick(0,sync=m.EPOCH+2,failed=True)
        self.assertEqual((d.state.strategy,d.state.faults),("S0",1))
        rows = events(d,"AMBIENT_FAULT")
        self.assertEqual(len(rows),2)
        restored = rows[-1]
        self.assertNotEqual(restored["event_id"],original["event_id"])
        self.assertEqual(restored["started_at"],m.iso(m.EPOCH+2))
        self.assertEqual(restored["config_version"],m.schedule()["config_version"])
        self.assertIn(restored["event_id"],d.messages[-2]["active_event_ids"])
        for t in (1,2,3):
            d.tick(t,lit=True)
        rows = events(d,"AMBIENT_FAULT")
        self.assertEqual([x["phase"] for x in rows],["DEGRADED","DEGRADED","RECOVERED"])
        self.assertEqual(rows[-1]["event_id"],restored["event_id"])
        self.assertEqual(rows[-1]["started_at"],restored["started_at"])
        self.assertNotIn(restored["event_id"],d.messages[-2]["active_event_ids"])

    def test_v02_frozen_config(self):
        d = self.d
        original = m.schedule(0)
        label = "舊版 0:測試|甲"
        original["config_version"] = original["threshold"]["version"] = label
        d.tick(0,m.incoming(original),m.EPOCH)
        d.tick(1,m.incoming(m.schedule(1)))
        self.assertEqual(d.messages[-1]["config_version"],label)
        d.restart()
        d.tick(0,sync=m.EPOCH+2)
        self.assertEqual((d.state.version,d.state.frozen),(1,0))
        self.assertEqual(d.messages[-1]["config_version"],label)

    def test_v03_clock_returns_during_failure(self):
        d = self.d
        d.start()
        d.tick(1,sync=m.EPOCH+500,failed=True)
        d.tick(2,sync=m.EPOCH+2,failed=True)
        self.assertEqual(d.state.strategy,"S0")
        rows = events(d,"AMBIENT_FAULT")
        self.assertEqual([e["control_strategy"] for e in rows],["BLOCKED","S0"])
        old,new = rows
        self.assertIsNone(old["started_at"])
        self.assertIn(old["event_id"],d.session.unresolved)
        self.assertNotIn(old["event_id"],d.messages[-2]["active_event_ids"])
        self.assertIn(new["event_id"],d.messages[-2]["active_event_ids"])
        self.assertEqual(new["started_at"],m.iso(m.EPOCH+2))
        for t in (3,4,5):
            d.tick(t,lit=True)
        rows = events(d,"AMBIENT_FAULT")
        self.assertEqual(len(rows),3)
        self.assertEqual((rows[-1]["event_id"],rows[-1]["phase"]),(new["event_id"],"RECOVERED"))
        self.assertEqual([j["strategy"] for j in notices(d,rows*2)],["BLOCKED","S0","NORMAL"])

    def test_v03_suspect_during_open_incident(self):
        d = self.d
        d.start()
        d.tick(1,d.command("OFF"),failed=True)
        state,packets = d.session.cycle(d.runloop,301,ambient=0)
        self.assertEqual(state.strategy,"S0")
        rows = events(d,"AMBIENT_FAULT")
        for packet in packets:
            msg = d.rx.accept(packet.raw,packet.topic,m.START)
            if msg.get("event_type")=="AMBIENT_FAULT":
                rows.append(msg)
        self.assertEqual(rows[-1]["ambient_health"],"SUSPECT")
        self.assertEqual([j["strategy"] for j in notices(d,rows*2)],["MANUAL","S0"])

    def test_v04_recovery_after_heartbeat(self):
        d = self.d
        d.start()
        d.tick(1,sync=m.EPOCH+500)
        d.tick(2,sync=m.EPOCH+2,failed=True)
        for t in (3,4,5):
            d.tick(t,lit=True)
        rows = [x for x in d.log if x["kind"] in ("event","status")]
        recovery = events(d,"AMBIENT_FAULT")[-1]
        self.assertEqual(rows[-1]["error"],"RECONCILE")
        delayed = [x for x in rows if x is not recovery]+[recovery]
        for order in (rows,delayed):
            jobs = notices(d,order*2)
            self.assertEqual([j["phase"] for j in jobs if j["event_type"]=="AMBIENT_FAULT"],
                             ["DEGRADED","RECOVERED"])

    def test_v05_late_request_isolated(self):
        d = self.d
        d.start()
        d.tick(1,d.command(),confirm=False)
        old = next(p for p in d.batch if p.topic.endswith("/event"))
        d.tick(2,lit=True)
        confirmed = next(x for x in d.messages if x["kind"]=="event")
        received = [confirmed]
        with self.assertRaisesRegex(ValueError,"revision"):
            d.rx.accept(old.raw,old.topic,m.START)
        try:
            d.tick(11,lit=True)
        except ValueError as exc:
            self.fail(f"遲到的舊修訂中斷後續批次：{exc}")
        self.assertIn(old,d.batch)
        self.assertEqual([x["kind"] for x in d.messages],["ack","status","telemetry"])
        self.assertEqual(d.rx.events[confirmed["event_id"]],confirmed)
        self.assertEqual(d.rx.revision_gaps,[(confirmed["event_id"],1,1)])
        self.assertEqual(d.rx.stale_revisions,[(confirmed["event_id"],1,2)])
        self.assertFalse(d.session.pending)
        self.assertEqual(d.state.calls,2)
        self.assertEqual(len(notices(d,received+[json.loads(old.raw),confirmed])),1)
