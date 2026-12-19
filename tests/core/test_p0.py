"""D01～D04 的合成反例。每次重啟都結束前一個 C++ 程序，只共用隔離磁碟。"""
import unittest

import test_monitor as optical
import test_mqtt as mqtt
import test_planner as solar
from test_planner import EPOCH, KEY, schedule, tick


class SafetyTests(unittest.TestCase):
    def fixture(self, cls):
        case = cls()
        self.addCleanup(case.doCleanups)
        case.setUp()
        return case

    def device(self):
        d = self.fixture(mqtt.MqttTests)
        d.start()
        return d

    def test_d01_persistent_lock(self):
        p = self.fixture(solar.PlannerTests)
        a, b = p.play(tick(0, EPOCH, schedule(), failed=True), tick(4, failed=True))
        self.assertEqual((a.on, b.on, b.faults & 2), (1, 0, 2))
        c, = p.play(tick(0, EPOCH+6, restore=True, failed=True))
        self.assertEqual((c.version, c.on, c.strategy, c.faults & 2), (3, 0, "BLOCKED", 2))

    def test_d01_manual_cannot_bypass_lock(self):
        d = self.device()
        d.tick(1, mqtt.command())
        d.tick(5)
        self.assertTrue(d.state.faults & 2)
        d.restart()
        d.tick(0, mqtt.incoming(schedule(4)), EPOCH+6)
        self.assertEqual(d.tick(1, mqtt.command(n=9))[0]["result"], "REJECTED")
        self.assertFalse(d.state.on)

    def test_d01_off_lease_without_network(self):
        d = self.device()
        d.tick(1, mqtt.command("OFF"), failed=True)
        self.assertTrue(d.state.manual)
        d.restart()
        d.tick(0, online=False, failed=True)
        self.assertEqual((d.state.now, d.state.on), (0, 0))
        d.tick(1, sync=EPOCH+10, online=False, failed=True)
        self.assertEqual((d.state.version, d.state.manual, d.state.on), (3, 1, 0))
        d.tick(291, online=False, failed=True)
        self.assertEqual((d.state.on, d.state.strategy), (1, "S0"))

    def test_d01_no_restore_on(self):
        d = self.device()
        d.tick(1, mqtt.command())
        d.restart()
        d.tick(0, sync=EPOCH+3, online=False)
        self.assertEqual((d.state.version, d.state.on, d.state.manual), (3, 0, 0))

    def test_d01_closed_night(self):
        p = self.fixture(solar.PlannerTests)
        end = EPOCH+10
        p.play(tick(0, end, schedule(), failed=True), cutoff=end-KEY)
        r, = p.play(tick(0, end+1, restore=True, failed=True))
        self.assertEqual((r.on, r.version), (0, 3))

    def test_d01_bad_guard(self):
        for damage in ("missing", "truncated", "checksum", "foreign", "interrupted"):
            with self.subTest(damage=damage):
                d = self.device()
                d.stop(d.runloop)
                guard = d.directory/"guard.bin"
                if damage == "missing":
                    guard.unlink(missing_ok=True)
                elif damage == "checksum":
                    data = bytearray(guard.read_bytes())
                    data[-1] ^= 1
                    guard.write_bytes(data)
                elif damage == "foreign":
                    other = self.device()
                    guard.write_bytes((other.directory/"guard.bin").read_bytes())
                elif damage == "interrupted":
                    (d.directory/"guard.bin.tmp").write_bytes(b"incomplete")
                else:
                    guard.write_bytes(b"broken")
                d.start_runner()
                d.tick(0, mqtt.incoming(schedule(4)), EPOCH+3, failed=True)
                self.assertEqual((d.state.on, d.state.strategy), (0, "BLOCKED"))
                self.assertIn("GUARD_INVALID", [m.get("decision_reason") for m in d.messages])

    def test_d01_write_failure_before_s0(self):
        d = self.device()
        # 在隔離目錄內占用暫存檔路徑，迫使本次安全狀態寫入失敗。
        (d.directory/"guard.bin.tmp").mkdir()
        d.tick(1, failed=True)
        self.assertEqual((d.state.on, d.state.calls, d.state.strategy), (0, 1, "BLOCKED"))
        self.assertIn("GUARD_WRITE_FAILED", [m.get("decision_reason") for m in d.messages])
        d.restart()
        d.tick(0, sync=EPOCH+2, failed=True)
        self.assertEqual((d.state.on, d.state.faults & 2), (0, 2))

    def test_d02_boot_off_and_no_retry(self):
        d = self.device()
        d.tick(1, lit=True)
        d.tick(7, lit=True)
        d.tick(8, failed=True, lit=True)
        self.assertEqual((d.state.on, d.state.calls, d.state.faults & 2), (0, 1, 2))
        self.assertEqual(sum(x.get("event_type")=="LAMP_FAULT" for x in d.log), 1)

    def test_d02_unknown_or_lit_boot(self):
        for feedback in ("UNKNOWN", "ON"):
            with self.subTest(feedback=feedback):
                states, events = optical.run([optical.row(t, health="INVALID", feedback=feedback)
                                              for t in (0, 4)])
                self.assertEqual([s[0] for s in states], [0, 0])
                self.assertTrue(any(e["event_type"]=="LAMP_FAULT" for e in events))

    def test_d02_boot_first_sample_after_deadline(self):
        states, events = optical.run([optical.row(5, health="INVALID", feedback="OFF")])
        self.assertEqual(states[0][:3], (0,0,"BLOCKED"))
        self.assertIn("FEEDBACK_LATE", [e["decision_reason"] for e in events])

    def test_d02_late_first_on(self):
        d = self.device()
        d.tick(1, mqtt.command())
        d.tick(10, lit=True)
        self.assertEqual((d.state.on, d.state.strategy), (0, "BLOCKED"))
        self.assertEqual([x["phase"] for x in d.log if x.get("event_type")=="LAMP_ON"],
                         ["REQUESTED", "FAILED"])

    def test_d02_sample_deadline(self):
        # 第 120 秒發令，125 秒處理。仍須同時符合新鮮度與採樣期限。
        for stamp, expected in [(120000, False), (123999, True), (124000, True), (124001, False)]:
            with self.subTest(stamp=stamp):
                states, events = optical.run([optical.row(t) for t in (0,60,120)] +
                                             [optical.row(125, feedback="ON", lamp=stamp)])
                self.assertEqual(states[-1][0], int(expected))
                self.assertEqual(any(e["phase"]=="CONFIRMED" for e in events), expected)

    def test_d03_ttl_sync(self):
        for elapsed in (4, 5, 6):
            for offset in (0, 3600):
                with self.subTest(elapsed=elapsed, offset=offset):
                    p = self.fixture(solar.PlannerTests)
                    sync = EPOCH+elapsed+offset
                    _, result = p.play(tick(0, EPOCH, schedule()),
                                       tick(elapsed, sync, failed=True), ttl=5)
                    self.assertEqual((result.now, result.on), (0, 0) if offset else (sync, 1))

    def test_d03_sync_after_expired_poll(self):
        p = self.fixture(solar.PlannerTests)
        _, expired, bad, ok = p.play(tick(0, EPOCH, schedule()), tick(5),
                                    tick(6, EPOCH+3600, failed=True),
                                    tick(7, EPOCH+3601, failed=True), ttl=5)
        self.assertEqual((expired.now, bad.now, bad.on, ok.on), (0, 0, 0, 1))

    def test_d04_single_extreme(self):
        for value in (0, 4095):
            with self.subTest(value=value):
                p = self.fixture(solar.PlannerTests)
                first, healthy = p.play(tick(0, EPOCH, schedule(), x=value), tick(1))
                self.assertEqual((first.strategy,first.on,first.faults & 1), ("HOLD",0,0))
                self.assertEqual((healthy.strategy,healthy.on), ("NORMAL",0))

    def test_d04_persistent_and_diagnosed(self):
        p = self.fixture(solar.PlannerTests)
        rows = p.play(tick(0, EPOCH, schedule(), x=0), tick(1,x=0), tick(60,x=0))
        self.assertEqual([r.strategy for r in rows], ["HOLD","HOLD","S0"])
        self.assertTrue(rows[-1].on)
        q = self.fixture(solar.PlannerTests)
        fault, = q.play(tick(0,EPOCH,schedule(),failed=True))
        self.assertEqual((fault.strategy, fault.on), ("S0",1))
