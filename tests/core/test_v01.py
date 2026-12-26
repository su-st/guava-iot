"""V01：裝置重啟，主機及通知帳本持續運作。"""
import json
import subprocess
import unittest

import test_mqtt as m


class BootTests(unittest.TestCase):
    def setUp(self):
        self.template = dict(m.SIM)
        d = self.d = m.MqttTests()
        self.addCleanup(d.doCleanups)
        d.setUp()
        d.start()
        self.host = d.rx
        self.old = d.rx.cfg["device_boot"]
        self.packet = m.command(target_boot_id=self.old)
        self.assertEqual(d.tick(1,self.packet)[0]["result"],"ACCEPTED")
        d.tick(2,lit=True)
        self.before = [x for x in d.log if x["kind"]=="event"]
        self.assertEqual([x["phase"] for x in self.before],["REQUESTED","CONFIRMED"])

    def test_replay_before_expiry(self):
        d = self.d
        d.restart()
        ack = d.tick(0,self.packet,m.EPOCH+3)
        self.assertEqual((d.state.on,d.state.calls,ack),(0,1,[]))
        self.assertEqual(d.session.error,"boot")
        self.assertFalse(d.session.commands)
        self.assertEqual(d.messages[-2]["active_event_ids"],[])
        d.tick(1,self.packet)
        self.assertEqual((d.state.on,d.state.calls),(0,1))

    def test_distinct_boot_and_retained_host(self):
        d = self.d
        d.restart()
        d.tick(0,sync=m.EPOCH+3)
        new = d.rx.cfg["device_boot"]
        self.assertNotEqual(self.old,new)
        self.assertIs(self.host,d.rx)
        self.assertEqual(json.loads(d.session.will().raw)["boot_id"],new)
        self.assertEqual(d.rx.events[self.before[-1]["event_id"]],self.before[-1])
        for msg in self.before:
            with self.assertRaisesRegex(ValueError,"boot"):
                d.rx.accept(m.encode(msg),d.rx.topic("event"),m.START,retained=False)
        self.assertEqual(d.rx.cfg["device_boot"],new)

    def test_status_cannot_select_boot(self):
        old_status = next(x for x in self.d.log if x["kind"]=="status")
        host = m.SimulationHost()
        for start in (False, True):
            if start:
                host.start_device()
            expected = host.cfg["device_boot"]
            for retained in (False, True):
                with self.assertRaisesRegex(ValueError,"boot"):
                    host.accept(m.encode(old_status),host.topic("status"),m.START,retained)
                self.assertEqual(host.cfg["device_boot"],expected)
        # 開機即隔離，不能等待第一次校時或心跳才拒絕過去的目標。
        cold = m.Session()
        with self.assertRaisesRegex(ValueError,"boot"):
            cold.receive(self.packet)
        self.assertEqual(m.SIM,self.template)

    def test_reconnect_keeps_boot_and_ack(self):
        d = self.d
        ack = next(x for x in d.log if x["kind"]=="ack")
        d.tick(3,online=False,lit=True)
        self.assertEqual(d.tick(4,self.packet,lit=True),[ack])
        self.assertEqual(d.messages[-2]["boot_id"],self.old)
        self.assertEqual(d.state.calls,2)

    def test_new_command_and_event_ids(self):
        d = self.d
        d.restart()
        d.tick(0,sync=m.EPOCH+3)
        boot = d.rx.cfg["device_boot"]
        fresh = m.command(n=8,now=m.EPOCH+3,target_boot_id=boot)
        ack = d.tick(1,fresh)
        self.assertEqual(ack[0]["result"],"ACCEPTED")
        self.assertEqual(d.tick(2,fresh,lit=True),ack)
        self.assertEqual((d.state.on,d.state.calls),(1,2))
        after = [x for x in d.log if x.get("command_id")=="c8" and x["kind"]=="event"]
        self.assertEqual([x["phase"] for x in after],["REQUESTED","CONFIRMED"])
        self.assertNotEqual(self.before[0]["event_id"],after[0]["event_id"])
        self.assertEqual(set(self.host.events),{self.before[0]["event_id"],after[0]["event_id"]})
        subprocess.run(["node","tests/core/boot.cjs"],input=m.encode([
            [self.old,self.before],[boot,after]]),check=True,timeout=10)
