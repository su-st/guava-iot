"""MQTT v1.1 合成日照快照 → 離線快取、控制與候選比較。"""
import os
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from contracts.v1.validate import BASE, SIM, Receiver, encode, load, time
from firmware.guava_controller.src.mqtt.snapshot import fields

START = time(SIM["now"])
DAY = START.replace(hour=0, minute=0)
EPOCH = int(START.timestamp())
KEY = int(DAY.timestamp())


def epoch(value):
    return int(time(value).timestamp()) if value else 0


def schedule(version=3, offset=None, shift=0):
    m = load(BASE/"examples/valid/schedule.json")
    m["schedule_version"] = version
    if shift:
        for d in m["days"]:
            for k in ("calc_sunrise", "calc_sunset", "cwa_sunrise", "cwa_sunset"):
                d[k] = (time(d[k])+timedelta(days=shift)).isoformat()
            d["date"] = d["calc_sunset"][:10]
        m["timestamp"] = m["updated_at"] = m["calibration"]["frozen_at"] = (
            DAY+timedelta(days=shift)).isoformat()
        m["valid_until"] = (DAY+timedelta(days=shift+2)).isoformat()
        m["calibration"]["target_date"] = m["days"][1]["date"]
    if offset is not None:
        day = m["days"][1]
        sunset = time(day["cwa_sunset"])
        dark = sunset+timedelta(minutes=offset)
        ready = dark+timedelta(seconds=SIM["dark_s"])
        m["calibration"].update(valid=True, n=3, offset_min=offset,
            training_dates=[(sunset-timedelta(days=n)).date().isoformat() for n in (3, 2, 1)],
            predicted_dark=dark.isoformat(), predicted_ready=max(time(day["calc_sunset"]), ready).isoformat(),
            s1_ready=max(sunset, ready).isoformat())
    return m


def pack(m):
    # 獨立驗證每包，再由 C++ 核對實際時鐘、快取版本與可用夜窗。
    r = Receiver()
    r.accept(encode(m), r.topic("schedule"), time(m["timestamp"]))
    return fields(m)


def tick(t, sync=0, update=None, restore=False, damaged=False, offline=False, failed=False,
         injected=True, lit=False, x=3000, b=1000, verified=True, aligned=True, clean=True):
    action = (2 if damaged else 1) if update else 3 if restore else 0
    return [t, sync, int(not offline), action, int(failed), int(injected), int(lit), x, b,
            int(verified), int(aligned), int(clean)] + (pack(update) if update else [])


class PlannerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=".venv", prefix="solar_")
        self.addCleanup(folder.cleanup)
        self.directory = Path(folder.name)

    def play(self, *ticks, ttl=86400, margin=0, cutoff=-1):
        header = [KEY-86400, KEY+86400*5, ttl, 5, margin, cutoff, SIM["dark_s"],
                  SIM["bright_s"], SIM["max_gap_s"], SIM["max_lease_s"], SIM["recovery_samples"]]
        data = "".join(" ".join(map(str, row))+"\n" for row in [header, *ticks])
        cmd = (["wsl.exe", "-d", "Ubuntu", "--", "./.venv/runner-linux"]
               if os.environ.get("GUAVA_WSL") == "1" else [".venv/runner.exe"])
        lines = subprocess.check_output([*cmd, "--planner", self.directory.name],
                                        input=data, text=True).splitlines()
        self.assertEqual(len(lines), len(ticks))
        names = ("now accepted version frozen night stop low on calls strategy source faults ready "
                 "a1 s1 t1 why1 a2 s2 t2 why2")
        return [SimpleNamespace(**dict(zip(names.split(), [int(x) if x.isdecimal() else x
                                                          for x in line.split()], strict=True))) for line in lines]

    def test_holdover_and_ttl(self):
        a, b, c = self.play(tick(0, EPOCH, schedule(), failed=True),
                            tick(4, failed=True, offline=True, lit=True),
                            tick(5, failed=True, offline=True, lit=True), ttl=5)
        self.assertEqual((a.strategy, b.now, b.on, b.faults & 8), ("S0", EPOCH+4, 1, 8))
        self.assertEqual((c.now, c.on, c.strategy, c.s1), (0, 0, "BLOCKED", "UNKNOWN"))

    def test_jump_and_recovery(self):
        for mono, sync in [(3, EPOCH-6), (3, EPOCH+9), (1, 0), (3, 1)]:
            _, bad, ok = self.play(tick(2, EPOCH, schedule(), failed=True),
                                   tick(mono, sync, failed=True), tick(4, EPOCH+2, failed=True))
            self.assertEqual((bad.now, bad.on, ok.on), (0, 0, 1))

    def test_small_backward_sync_holds_time(self):
        # 上次時間 EPOCH+1，校時早 2 秒仍在 max_jump 內。時間停住，不倒退、不失效。
        rows = self.play(tick(2, EPOCH, schedule(), failed=True), tick(3, failed=True, lit=True),
                         tick(4, EPOCH, failed=True, lit=True), tick(5, failed=True, lit=True),
                         tick(6, failed=True, lit=True))
        self.assertEqual([r.now-EPOCH for r in rows], [0, 1, 1, 1, 2])
        self.assertTrue(all(r.on for r in rows))
        # 每次都略早時，累計倒退仍不可超過 max_jump。
        rows = self.play(tick(2, EPOCH+10, schedule(), failed=True), tick(2, EPOCH+6, failed=True),
                         tick(2, EPOCH+2, failed=True))
        self.assertEqual([r.now for r in rows], [EPOCH+10, EPOCH+10, 0])

    def test_reboot_revalidate_and_corruption(self):
        self.play(tick(0, EPOCH, schedule()))
        cold, warm = self.play(tick(0, restore=True), tick(1, EPOCH+2, restore=True, failed=True))
        self.assertEqual((cold.now, cold.accepted, cold.on, warm.on), (0, 0, 0, 1))
        path = self.directory/"schedule.bin"
        path.write_bytes(path.read_bytes()[:-1])
        bad, = self.play(tick(0, EPOCH, restore=True, failed=True))
        self.assertEqual((bad.accepted, bad.on), (0, 0))

    def test_atomic_and_monotonic(self):
        rows = self.play(tick(0, EPOCH, schedule()), tick(1, update=schedule()),
                         tick(2, update=schedule(2)), tick(3, update=schedule(4), damaged=True))
        self.assertEqual([r.accepted for r in rows], [1, 0, 0, 0])
        self.assertEqual(self.play(tick(0, EPOCH+4, restore=True))[0].version, 3)
        replay, = self.play(tick(0, EPOCH+5, schedule(2)))
        self.assertEqual((replay.accepted, replay.version), (0, 3))

    def test_midnight_freeze(self):
        midnight = KEY+86400
        next_day = schedule(4, shift=1)
        next_day["threshold"]["on_below"] = 1500
        a, b = self.play(tick(0, midnight-1, schedule(offset=3)), tick(1, update=next_day))
        self.assertEqual((a.night, b.night, b.version, b.frozen, b.low, b.s1),
                         (KEY, KEY, 4, 3, 1900, "ON"))
        c, d = self.play(tick(0, midnight+600, restore=True), tick(63000))
        self.assertEqual((c.low, d.low, d.night), (1900, 1500, midnight))

    def test_expiration_and_missing_pair(self):
        m = schedule()
        m["valid_until"] = (START+timedelta(seconds=2)).isoformat()
        a, b = self.play(tick(0, EPOCH, m, failed=True), tick(2, failed=True))
        self.assertEqual((a.on, b.on, b.strategy), (1, 0, "BLOCKED"))
        c, = self.play(tick(0, EPOCH+86400, schedule(), failed=True))
        self.assertEqual((c.on, c.source), (0, "NONE"))

    def test_fixed_cutoff_and_margin(self):
        for params, end in [({"cutoff": 86410}, KEY+86410),
                            ({"margin": 60}, KEY+86400+6*3600+1800)]:
            # 兩種不同截止政策須分開儲存，否則第一案已關閉的同一夜會阻止第二案。
            with tempfile.TemporaryDirectory(dir=".venv", prefix="solar_") as folder:
                self.directory = Path(folder)
                a, b = self.play(tick(0, end-1, schedule(offset=1), failed=True),
                                 tick(1, failed=True, lit=True), **params)
            self.assertEqual((a.on, b.on, b.stop, b.s2), (1, 0, end, "OFF"))

    def test_source_revocation(self):
        m = schedule(4)
        m["days"][2].update(cwa_valid=False, cwa_source=None, cwa_sunset=None,
                            cwa_sunrise=None, rise_diff_min=None, set_diff_min=None)
        a, b = self.play(tick(0, EPOCH, schedule(), failed=True), tick(1, update=m, failed=True))
        self.assertEqual((a.on, b.accepted, b.source, b.on, b.s1), (1, 1, "FIELD", 0, "UNKNOWN"))

    def test_s0_exclusive(self):
        r, = self.play(tick(0, EPOCH, schedule(offset=12), failed=True))
        self.assertEqual((r.strategy, r.calls, r.on, r.s1, r.s2), ("S0", 2, 1, "OFF", "OFF"))

    def test_s2_dark_and_no_actuation(self):
        a, b, c, d = self.play(tick(0, EPOCH, schedule(offset=1)), tick(60), tick(120),
                               tick(121, clean=False))
        self.assertEqual((a.t1, b.s2, c.t2, d.s2, d.calls), (EPOCH, "OFF", EPOCH+120, "ON", 1))
        self.assertFalse(any(r.on for r in (a,b,c,d)))  # 只有開機 OFF
        m = load(BASE/"examples/valid/telemetry.json")
        for k in ("1", "2"):
            m["candidate_s"+k] = dict(available=bool(getattr(c, "a"+k)), decision=getattr(c, "s"+k),
                at=datetime.fromtimestamp(getattr(c, "t"+k), START.tzinfo).isoformat(), reason=getattr(c, "why"+k))
        m.update(timestamp=(START+timedelta(seconds=120)).isoformat(), lamp_command="OFF", lamp_feedback="OFF")
        r = Receiver()
        r.accept(encode(m), r.topic("telemetry"), START+timedelta(seconds=120))

    def test_shadow_exclusions(self):
        m = schedule(offset=1)
        for flags in (dict(clean=False), dict(aligned=False), dict(verified=False), dict(b=4000)):
            a, b, c = self.play(tick(0, EPOCH, m), tick(60, **flags), tick(120))
            self.assertEqual((a.s1, b.s2, c.s2), ("ON", "S0", "OFF"))
        for flags in (dict(lit=True), dict(injected=False)):
            self.assertEqual(self.play(tick(0, EPOCH, m, **flags))[0].s1, "UNKNOWN")
        # 重開後同版本的不同內容不可覆蓋原有預測。
        repeat, = self.play(tick(0, EPOCH, schedule()))
        self.assertEqual((repeat.accepted, repeat.s1), (0, "ON"))

    def test_no_history(self):
        r, = self.play(tick(0, EPOCH, schedule()))
        self.assertEqual((r.s1, r.s2, r.ready), ("S0", "S0", 0))

    def test_lit_before_injection_or_during_wait(self):
        m = schedule(offset=1)
        _, after = self.play(tick(0, EPOCH, m, lit=True), tick(60))
        self.assertEqual((after.s1, after.s2), ("UNKNOWN", "UNKNOWN"))
        rows = self.play(tick(0, EPOCH, m), tick(60, lit=True), tick(120), tick(180), tick(240))
        self.assertEqual((rows[-1].s1, rows[-1].s2), ("ON", "S0"))

    def test_expired_disk_still_rejects_rollback(self):
        m = schedule(5)
        m["valid_until"] = (START+timedelta(seconds=2)).isoformat()
        self.play(tick(0, EPOCH, m))
        r, = self.play(tick(0, EPOCH+3, schedule(4), failed=True))
        self.assertEqual((r.accepted, r.on), (0, 0))

    def test_bright_gap_and_late_injection(self):
        _, a, b, c = self.play(tick(0, EPOCH, schedule(offset=1), injected=False),
                               tick(60, b=2500), tick(120), tick(241))
        self.assertEqual((a.t1, a.s2, b.s2, c.s2), (EPOCH+60, "OFF", "OFF", "OFF"))

    def test_healthy_r3_independent_of_forecast(self):
        m = schedule(offset=20)
        m["threshold"]["direction"] = "BRIGHTER_LOW"
        a, b, c = self.play(tick(0, EPOCH, m), tick(60), tick(120))
        self.assertEqual((a.on, b.on, c.on, c.strategy, c.s1), (0, 0, 1, "NORMAL", "OFF"))

    def test_two_forecast_bases(self):
        m = schedule(offset=-10)
        r, = self.play(tick(0, EPOCH, m))
        self.assertEqual((r.ready, r.s1), (epoch(m["days"][1]["calc_sunset"]), "ON"))
        m["schedule_version"] += 1
        m["calibration"]["s1_ready"] = m["calibration"]["predicted_ready"]
        # 使用獨立快取，避免已凍結的預測遮蔽錯誤版本。
        with tempfile.TemporaryDirectory(dir=".venv", prefix="solar_") as folder:
            self.directory = Path(folder)
            r, = self.play(tick(0, EPOCH, m, failed=True))
            self.assertEqual((r.s1, r.strategy, r.on), ("S0", "S0", 1))

    def test_daylight_change_resets_duration(self):
        a, b = schedule(), schedule(4)
        for m in (a, b):
            m["timestamp"] = m["updated_at"]
        b["threshold"]["on_below"] = 1500
        sunset = epoch(a["days"][1]["calc_sunset"])
        rows = self.play(tick(0, sunset-120, a, x=1000), tick(60, update=b, x=1000),
                         tick(120, x=1000), tick(180, x=1000))
        self.assertEqual([r.on for r in rows], [0, 0, 0, 1])
