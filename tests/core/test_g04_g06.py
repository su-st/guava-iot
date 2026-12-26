"""第三次審查 G04、G06。使用 C++ Mock、MQTT v1.1 封包及模擬通知。"""
import unittest

import test_mqtt as m
from test_p1 import events, notices


class ReviewThreeTests(unittest.TestCase):
    def setUp(self):
        self.d = m.MqttTests()
        self.addCleanup(self.d.doCleanups)
        self.d.setUp()
        self.d.start()

    def test_g04_type_collision_then_real_recovery(self):
        d = self.d
        d.tick(1, failed=True)
        first, = events(d, "AMBIENT_FAULT")
        eid = first["event_id"]
        forged = dict(first, event_type="CWA_FAULT", revision=2, seq=100)
        with self.subTest(step="衝突隔離"):
            self.assertIsNone(d.rx.consume(m.incoming(forged), m.START))
            self.assertEqual(d.rx.events[eid], first)
            self.assertEqual(d.rx.event_conflicts, [(eid, 2, "event_type")])
        d.tick(2, lit=True, failed=True)
        for t in (3, 4, 5):
            d.tick(t, lit=True)
        rows = events(d, "AMBIENT_FAULT")
        self.assertEqual([(x["revision"], x["phase"]) for x in rows],
                         [(1, "DEGRADED"), (2, "RECOVERED")])
        self.assertEqual(d.rx.events[eid], rows[-1])
        self.assertEqual([x["phase"] for x in notices(d, rows)], ["DEGRADED", "RECOVERED"])
        self.assertFalse(d.rx.revision_gaps or d.rx.stale_revisions or d.session.pending)

    def test_g04_start_and_phase_before_commit(self):
        d = self.d
        d.tick(1, failed=True)
        first, = events(d, "AMBIENT_FAULT")
        eid = first["event_id"]
        for reason, change in (("started_at", dict(started_at=m.iso(m.EPOCH))),
                               ("phase", dict(phase="CONFIRMED"))):
            with self.subTest(reason=reason):
                packet = m.incoming(dict(first, revision=5, seq=100, **change))
                m.Receiver(d.rx.cfg).accept(packet.raw, packet.topic, m.START)
                self.assertIsNone(d.rx.consume(packet, m.START))
                self.assertEqual(d.rx.events[eid], first)
                self.assertIn((eid, 5, reason), d.rx.event_conflicts)
                self.assertFalse(d.rx.revision_gaps)
        wrong_boot = dict(first, revision=2, event_type="CWA_FAULT", boot_id="other")
        with self.assertRaisesRegex(ValueError, "boot"):
            d.rx.consume(m.incoming(wrong_boot), m.START)

    def test_g04_lamp_closed(self):
        d = self.d
        d.tick(1, d.command())
        d.tick(2, lit=True)
        _, closed = events(d, "LAMP_ON")
        packet = m.incoming(dict(closed, revision=3, phase="FAILED", seq=100))
        with self.assertRaisesRegex(ValueError, "phase"):
            d.rx.accept(packet.raw, packet.topic, m.START, packet.retain)
        self.assertIsNone(d.rx.consume(packet, m.START))
        self.assertEqual(d.rx.events[closed["event_id"]], closed)

    def test_g06_nonzero_fraction_never_actuates(self):
        d = self.d
        for t, (field, offset) in enumerate((("timestamp", 0), ("expires_at", 30),
                                              ("lease_until", 300)), 1):
            with self.subTest(field=field):
                now = m.EPOCH + t
                value = m.iso(now + offset).replace("+08:00", ".0000001+08:00")
                packet = d.command(n=10+t, now=now, **{field: value})
                ack, = d.tick(t, packet)
                self.assertEqual((ack["result"], ack["reason"]), ("REJECTED", "SUBSECOND_UNSUPPORTED"))
                self.assertEqual((d.state.on, d.state.calls), (0, 1))
        self.assertFalse(events(d, "LAMP_ON"))

    def test_g06_zero_fraction_and_null_lease(self):
        d = self.d
        def exact(offset):
            return m.iso(m.EPOCH + offset).replace("+08:00", ".0000000+08:00")
        ack, = d.tick(1, d.command(timestamp=exact(1), expires_at=exact(31), lease_until=exact(301)))
        self.assertEqual((ack["result"], d.state.on), ("ACCEPTED", 1))
        auto, = d.tick(2, d.command("AUTO", n=8, now=m.EPOCH+2), lit=True)
        self.assertEqual((auto["result"], auto["mode"]), ("ACCEPTED", "AUTO"))
