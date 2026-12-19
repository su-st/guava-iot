"""離線 Mock → C++ 控制與異常轉換 → MQTT v1.1 接收端。無網路傳輸。"""
import os
import subprocess
import unittest
from datetime import datetime

from contracts.v1.validate import BASE, SIM, Receiver, encode, load, time

CLOCK = time(SIM["now"])
SCHEDULE = load(BASE/"examples/valid/schedule.json")
# 僅供這組測試注入，正式值留空。
SUSPECT, TIMEOUT, MAX_AGE = 5, 4, 2
HEALTH = ("MISSING", "VALID", "SUSPECT", "INVALID", "STALE", "RECOVERING")
FEEDBACK = ("UNKNOWN", "PENDING", "ON", "OFF")


def row(t, x=1000, health="VALID", feedback="OFF", stamp=None, lamp=None,
        field=True, official=True, clock=True, online=True):
    return (int(CLOCK.timestamp())+t, t, int(clock), int(online), int(field), int(official),
            x, HEALTH.index(health), t*1000 if stamp is None else stamp,
            FEEDBACK.index(feedback), t*1000 if lamp is None else lamp)


def iso(epoch):
    return datetime.fromtimestamp(int(epoch), CLOCK.tzinfo).isoformat() if int(epoch) else None


def run(rows):
    receiver = Receiver()
    s = receiver.accept(encode(SCHEDULE), receiver.topic("schedule"), CLOCK)
    threshold = s["threshold"]
    header = [threshold["on_below"], threshold["off_above"], SIM["dark_s"], SIM["bright_s"],
              SIM["max_gap_s"], SIM["max_lease_s"], SIM["recovery_samples"], SUSPECT, TIMEOUT, MAX_AGE]
    for source in ("calc", "cwa"):
        for stamp in (s["days"][1][source+"_sunset"], s["days"][2][source+"_sunrise"], s["valid_until"]):
            header.append(int(time(stamp).timestamp()))
    runner = (["wsl.exe", "-d", "Ubuntu", "--", "./.venv/runner-linux"]
              if os.environ.get("GUAVA_WSL") == "1" else [".venv/runner.exe"])
    data = "".join(" ".join(map(str, r))+"\n" for r in [header, *rows])
    output = subprocess.run([*runner, "--monitor"], input=data, capture_output=True,
                            text=True, check=True, timeout=30).stdout.splitlines()
    states, events = [], []
    for sample, line in zip(rows, output, strict=True):
        state, *changes = line.split("|")
        on, calls, strategy, source, quality, feedback, faults = state.split()
        # 既有情境統計運行中的目標變更。先驗證啟動 OFF，再獨立核對每輪增量。
        previous_on, previous_calls = states[-1][:2] if states else (0, 0)
        expected = previous_calls + (int(on) != previous_on)
        if int(calls) != 1 + expected:
            raise AssertionError((calls, expected, "開機 OFF 與目標變更次數不符"))
        states.append((int(on), int(calls)-1, strategy, HEALTH[int(quality)]))
        timestamp = iso(sample[0]) if sample[2] else None
        for change in changes:
            serial, start, kind, phase, severity, reason, revision = change.split()
            event = dict(schema_version=s["schema_version"], device_id=SIM["device_id"],
                         site_id=SIM["site_id"], data_source="simulation", kind="event",
                         boot_id=SIM["device_boot"], seq=len(events)+1, timestamp=timestamp,
                         time_valid=bool(sample[2]), ambient_health=HEALTH[int(quality)],
                         control_strategy=strategy, decision_reason=reason,
                         schedule_valid=not (int(faults)&32), candidate_s1=None, candidate_s2=None,
                         lamp_command="ON" if int(on) else "OFF", lamp_feedback=FEEDBACK[int(feedback)],
                         mode="AUTO", config_version=s["config_version"], schedule_version=s["schedule_version"],
                         event_id=f"{SIM['device_id']}-{SIM['device_boot']}-{serial}",
                         revision=int(revision), phase=phase, event_type=kind, severity=severity,
                         started_at=iso(start), recovered_at=timestamp if phase=="RECOVERED" else None,
                         action=strategy, basis="CWA" if strategy=="S0" else source,
                         limitations="MOCK_ONLY", command_id=None, notification_status="UNSENT",
                         normal_source=source, calibration_source="CWA")
            events.append(receiver.accept(encode(event), receiver.topic("event"),
                                          datetime.fromtimestamp(sample[0], CLOCK.tzinfo)))
    return states, events


class MonitorTests(unittest.TestCase):
    def test_duplicate_cannot_complete_dark_window(self):
        states, events = run([row(0),row(60),row(120,stamp=60000),row(121)])
        self.assertEqual([r[0] for r in states], [0,0,0,0])
        self.assertFalse(events)

    def test_persistent_suspect_and_recovery(self):
        states, events = run([row(0,health="SUSPECT"), row(4,health="SUSPECT"),
                              row(5,health="SUSPECT"), row(6,feedback="ON"),
                              row(7,feedback="ON"), row(8,feedback="ON"), row(9,feedback="ON")])
        self.assertEqual([r[2] for r in states], ["HOLD","HOLD","S0","S0","S0","NORMAL","NORMAL"])
        self.assertEqual(states[3][3], "RECOVERING")
        self.assertEqual(states[-1][1], 1)
        fault = [e for e in events if e["event_type"]=="AMBIENT_FAULT"]
        self.assertEqual([e["phase"] for e in fault], ["DEGRADED","RECOVERED"])
        self.assertEqual(fault[0]["event_id"], fault[1]["event_id"])

    def test_stale_no_cwa(self):
        states, events = run([row(0),row(61,stamp=0,official=False),row(62,stamp=0,official=False)])
        self.assertEqual(states[-1], (0,0,"BLOCKED","STALE"))
        self.assertCountEqual([e["event_type"] for e in events],
                              ["AMBIENT_FAULT","CWA_FAULT","SCHEDULE_FAULT"])

    def test_feedback_timeout_and_lock(self):
        states, events = run([row(0),row(60),row(120),row(123,feedback="ON",lamp=120000),
                              row(124),row(125),row(126,health="INVALID")])
        self.assertEqual(states[3][:2], (1,1))
        self.assertEqual(states[4][:3], (0,2,"BLOCKED"))
        self.assertEqual(states[-1][:3], (0,2,"BLOCKED"))
        self.assertEqual(sum(e["event_type"]=="LAMP_FAULT" for e in events),1)
        self.assertFalse(any(e["event_type"]=="LAMP_ON" and e["phase"]=="CONFIRMED" for e in events))

    def test_offline_optical_off(self):
        states, events = run([row(0,online=False),row(60),row(120),row(121,feedback="ON"),
                              row(122,3000,feedback="ON"),row(182,3000,feedback="ON"),row(183,3000)])
        self.assertEqual(states[-1][:2], (0,2))
        self.assertEqual([e["event_type"] for e in events if e["phase"]=="CONFIRMED"],
                         ["LAMP_ON","LAMP_OFF"])

    def test_untrusted_time_no_fake_recovery(self):
        states, events = run([row(0,clock=False),row(1)])
        self.assertEqual(states[0][:3], (0,0,"BLOCKED"))
        self.assertEqual(len(events),1)
        self.assertIsNone(events[0]["started_at"])

    def test_bad_sample_time(self):
        for bad in (row(1,stamp=2000),row(1,stamp=-1)):
            states, events = run([bad])
            self.assertEqual(states[0], (1,1,"S0","INVALID"))
            self.assertEqual(events[0]["basis"],"CWA")

    def test_confirmed_lamp_then_lost_feedback(self):
        states, events = run([row(0),row(60),row(120),row(121,feedback="ON"),
                              row(124,feedback="ON",lamp=121000),
                              row(128,feedback="ON",lamp=121000)])
        self.assertEqual(states[-1][:3], (0,2,"BLOCKED"))
        self.assertEqual([e["decision_reason"] for e in events if e["event_type"]=="LAMP_FAULT"],
                         ["FEEDBACK_UNCONFIRMED"])

    def test_source_switch_during_night(self):
        states, events = run([row(0),row(60,field=False),row(120,field=False),
                              row(121,feedback="ON",official=False),
                              row(122,feedback="ON",health="MISSING",official=False),
                              row(123,health="MISSING")])
        self.assertEqual(states[2][:3], (1,1,"NORMAL"))
        self.assertEqual(states[3][:3], (1,1,"NORMAL"))
        self.assertEqual(states[4][:3], (0,2,"BLOCKED"))
        self.assertEqual(states[5][:3], (1,3,"S0"))
        self.assertEqual(events[0]["normal_source"],"CWA")

    def test_recurrence_new_id(self):
        _, events = run([row(0,health="INVALID"),row(1,feedback="ON"),
                         row(2,feedback="ON"),row(3,feedback="ON"),
                         row(4,feedback="ON",health="INVALID")])
        faults = [e for e in events if e["event_type"]=="AMBIENT_FAULT"]
        self.assertEqual([e["phase"] for e in faults],["DEGRADED","RECOVERED","DEGRADED"])
        self.assertNotEqual(faults[0]["event_id"],faults[2]["event_id"])

    def test_clock_loss_while_on(self):
        states, events = run([row(0),row(60),row(120),row(121,feedback="ON"),
                              row(122,feedback="ON",clock=False),row(123)])
        self.assertEqual(states[4][:3], (0,2,"BLOCKED"))
        self.assertEqual(states[5][:3], (0,2,"NORMAL"))
        self.assertEqual([e["phase"] for e in events if e["event_type"]=="LAMP_OFF"], ["REQUESTED"])


if __name__ == "__main__":
    unittest.main()
