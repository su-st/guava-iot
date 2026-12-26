"""第五次審查。以實際 C++ Monitor 及 D 模擬主機驗證光學順序與事件交接。"""
import unittest

import test_mqtt as mqtt
from test_monitor import row, run, iso, CLOCK


class OpticalOrderTests(unittest.TestCase):
    def test_j01_old_or_conflicting_on_then_new_confirmation(self):
        for stamp in (120500, 121000):
            with self.subTest(stamp=stamp):
                rows = [row(t) for t in (0, 60, 120, 121)]
                rows += [row(122, feedback="ON", lamp=stamp),
                         row(123, feedback="ON", lamp=122000)]
                _, events = run(rows)
                confirmed = [e["timestamp"] for e in events if e["phase"] == "CONFIRMED"]
                self.assertEqual(confirmed, [iso(CLOCK.timestamp()+123)])

    def test_j01_old_off_never_unblocks_s0(self):
        for stamp in (0, 500, 1000):
            with self.subTest(stamp=stamp):
                states, _ = run([row(0), row(1, feedback="ON"),
                                 row(2, health="INVALID", lamp=stamp),
                                 row(3, health="INVALID", lamp=2000)])
                self.assertEqual(states[2][:3], (0, 0, "BLOCKED"))
                self.assertEqual(states[3][:3], (1, 1, "S0"))

    def test_j01_old_on_does_not_restart_deadline(self):
        rows = [row(t) for t in (0, 60, 120, 121, 122)]
        states, events = run(rows + [row(123, feedback="ON", lamp=121500), row(124)])
        self.assertEqual(states[-1][:3], (0, 2, "BLOCKED"))
        self.assertEqual([e["phase"] for e in events if e["event_type"] == "LAMP_ON"],
                         ["REQUESTED", "FAILED"])

    def test_j01_duplicate_cannot_clear_conflict(self):
        states, _ = run([row(0), row(1, feedback="ON", lamp=0),
                         row(2, health="INVALID", lamp=0), row(3, health="INVALID")])
        self.assertEqual([s[2] for s in states], ["NORMAL", "BLOCKED", "BLOCKED", "S0"])

    def test_j01_valid_repeat_future_and_reboot(self):
        states, _ = run([row(0), row(1, lamp=0), row(2, lamp=9000),
                         row(3, health="INVALID")])
        self.assertEqual([s[2] for s in states], ["NORMAL", "NORMAL", "BLOCKED", "S0"])
        # 新 Monitor 重新從單調時間零開始。
        states, _ = run([row(0, health="INVALID")])
        self.assertEqual(states[0][:3], (1, 1, "S0"))

    def test_j01_off_after_target_change(self):
        rows = [row(t) for t in (0, 60, 120)]
        rows += [row(121, feedback="ON"), row(122, 3000, feedback="ON"),
                 row(182, 3000, feedback="ON"), row(183, 3000, feedback="ON"),
                 row(184, 3000, lamp=182500), row(185, 3000)]
        _, events = run(rows)
        self.assertEqual([e["timestamp"] for e in events
                          if e["event_type"] == "LAMP_OFF" and e["phase"] == "CONFIRMED"],
                         [iso(CLOCK.timestamp()+185)])


class RetainedEventTests(unittest.TestCase):
    def setUp(self):
        self.rx = mqtt.SimulationHost()
        self.rx.cfg.update(mqtt.SIM)
        self.event = mqtt.load(mqtt.BASE/"examples/valid/event.json")

    def test_j02_strict_receiver(self):
        packet = mqtt.incoming(self.event, retain=True)
        with self.assertRaisesRegex(ValueError, "retained"):
            self.rx.accept(packet.raw, packet.topic, mqtt.START, True)
        self.assertFalse(self.rx.events)

    def test_j02_omitted_flag_is_not_live(self):
        packet = mqtt.Packet(self.rx.topic("event"), mqtt.encode(self.event))
        with self.subTest(entry="accept"):
            with self.assertRaisesRegex(ValueError, "retained"):
                self.rx.accept(packet.raw, packet.topic, mqtt.START)
        with self.subTest(entry="consume"):
            self.assertIsNone(self.rx.consume(packet, mqtt.START))
            self.assertFalse(self.rx.events or self.rx.revision_gaps)

    def test_j02_retained_then_live_then_duplicate(self):
        rx, event = self.rx, self.event
        for flag in (True, None, "false", 0):
            with self.subTest(flag=flag):
                self.assertIsNone(rx.consume(mqtt.incoming(event, retain=flag), mqtt.START))
                self.assertFalse(rx.events or rx.revision_gaps or rx.stale_revisions)
        live = mqtt.incoming(event, retain=False)
        self.assertEqual(rx.consume(live, mqtt.START), event)
        self.assertEqual(rx.revision_gaps, [(event["event_id"], 1, 1)])
        self.assertIsNone(rx.consume(live, mqtt.START))
        self.assertEqual(len(rx.stale_revisions), 1)

    def test_j02_retained_does_not_close_request(self):
        req = dict(self.event, revision=1, seq=1, phase="REQUESTED", lamp_feedback="OFF")
        self.rx.consume(mqtt.incoming(req), mqtt.START)
        self.assertIsNone(self.rx.consume(mqtt.incoming(self.event, retain=True), mqtt.START))
        self.assertEqual(self.rx.events[req["event_id"]], req)
        self.assertEqual(self.rx.consume(mqtt.incoming(self.event), mqtt.START), self.event)
