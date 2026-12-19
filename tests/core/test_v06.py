"""V06：v1.1 可接受小數秒，整秒轉接端不可靜默截斷。"""
import unittest

import test_mqtt as m
from contracts.v1.validate import time
from firmware.guava_controller.src.mqtt.snapshot import fields


def schedule(version=3):
    data = m.schedule(version)
    data["timestamp"] = data["updated_at"]
    return data


def checked(data, now):
    packet = m.incoming(data, retain=True)
    m.Receiver().accept(packet.raw, packet.topic, time(m.iso(now)), packet.retain)
    return packet


class SolarPrecision(unittest.TestCase):
    def setUp(self):
        self.d = m.MqttTests()
        self.addCleanup(self.d.doCleanups)
        self.d.setUp()

    def test_no_early_s0_at_fractional_sunset(self):
        d = self.d
        data = schedule()
        data["days"][1].update(cwa_sunset="2026-12-22T17:22:00.900+08:00",set_diff_min=-1.015)
        now = m.EPOCH-480
        d.tick(0,checked(data,now),now,failed=True)
        self.assertEqual((d.state.on,d.state.calls,d.state.strategy),(0,1,"BLOCKED"))
        self.assertFalse(d.state.accepted)
        self.assertEqual(d.messages[-2]["error"],"SUBSECOND_UNSUPPORTED")
        self.assertIsNone(d.messages[-1]["schedule_version"])
        self.assertFalse((d.directory/"schedule.bin").exists())
        d.tick(1,checked(schedule(),now+1),failed=True)
        self.assertTrue(d.state.accepted)
        self.assertEqual((d.state.on,d.state.strategy),(1,"S0"))

    def test_fractional_sunrise_keeps_cache_and_cutoff(self):
        d = self.d
        d.start()
        saved = (d.directory/"schedule.bin").read_bytes()
        update = schedule(4)
        update["timestamp"] = m.iso(m.EPOCH+1)
        update["days"][2].update(cwa_sunrise="2026-12-23T06:31:00.900+08:00",rise_diff_min=0.985)
        d.tick(1,checked(update,m.EPOCH+1),failed=True)
        self.assertEqual((d.state.accepted,d.state.version,d.state.strategy),(0,3,"S0"))
        self.assertEqual(d.messages[-2]["error"],"SUBSECOND_UNSUPPORTED")
        self.assertEqual((d.directory/"schedule.bin").read_bytes(),saved)
        d.restart()
        rise = int(time(schedule()["days"][2]["cwa_sunrise"]).timestamp())
        d.tick(0,sync=rise-1,failed=True)
        self.assertEqual((d.state.version,d.state.on),(3,1))
        d.tick(1,lit=True,failed=True)
        self.assertFalse(d.state.on)
        d.tick(2,failed=True)
        self.assertFalse(d.state.on)

    def test_field_and_official_precision_beyond_microseconds(self):
        for key in ("calc_sunrise","calc_sunset","cwa_sunrise","cwa_sunset"):
            with self.subTest(key=key):
                data = schedule()
                day = data["days"][1]
                day[key] = day[key].replace("+08:00",".0000001+08:00")
                checked(data,m.EPOCH)
                with self.assertRaisesRegex(ValueError,"SUBSECOND_UNSUPPORTED"):
                    fields(data)

    def test_whole_seconds_sunset_boundary(self):
        d = self.d
        data = schedule()
        day = data["days"][1]
        day["cwa_sunset"] = day["cwa_sunset"].replace("+08:00",".000+08:00")
        sunset = int(time(day["cwa_sunset"]).timestamp())
        d.tick(0,checked(data,sunset-1),sunset-1,failed=True)
        self.assertTrue(d.state.accepted)
        self.assertFalse(d.state.on)
        d.tick(1,failed=True)
        self.assertEqual((d.state.strategy,d.state.on),("S0",1))
        d.tick(2,lit=True,failed=True)
        self.assertEqual((d.state.on,d.state.calls),(1,2))

    def test_metadata_and_forecasts_are_not_truncated(self):
        for key in ("updated_at","timestamp","valid_until","frozen_at",
                    "predicted_dark","predicted_ready","s1_ready"):
            with self.subTest(key=key):
                data = m.schedule(offset=1)
                group = data if key in data else data["calibration"]
                group[key] = group[key].replace("+08:00",".1+08:00")
                if key=="frozen_at":
                    data["updated_at"] = m.iso(m.EPOCH-1)
                checked(data,m.EPOCH+1)
                with self.assertRaisesRegex(ValueError,"SUBSECOND_UNSUPPORTED"):
                    fields(data)
