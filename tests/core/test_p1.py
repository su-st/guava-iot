"""D05～D10 的跨層反例，沿用 C++ Mock 與 MQTT v1.1 驗證器。"""
import json
import subprocess
import unittest

import test_mqtt as m
import test_planner as p
from contracts.v1.validate import encode


def events(d, kind=None):
    return [x for x in d.log if x["kind"]=="event" and (kind is None or x["event_type"]==kind)]


def notices(d, rows):
    code = """
const {register}=require('./node-red/notify/policy.cjs');
const cfg={...require('./config/simulation.json'),device_boot:process.argv[1]};
const s={incidents:{},jobs:{}};
for (const m of JSON.parse(require('node:fs').readFileSync(0,'utf8')))
    register(s,'guava/sim/esp01/'+m.kind,m,cfg,require('node:crypto').randomUUID,0,false);
console.log(JSON.stringify(Object.values(s.jobs)));
"""
    return json.loads(subprocess.check_output(["node","-e",code,d.rx.cfg["device_boot"]],input=encode(rows),timeout=10))


class Integration(unittest.TestCase):
    def fixture(self, cls=m.MqttTests):
        case = cls()
        self.addCleanup(case.doCleanups)
        case.setUp()
        return case

    def test_d05_both_directions(self):
        d = self.fixture()
        d.start()
        d.tick(1,d.command())
        d.tick(2,d.command("OFF",8),lit=True)
        d.tick(3,d.command("AUTO",9),failed=True)
        pairs = events(d)
        confirmed = [e for e in pairs if e["phase"]=="CONFIRMED"]
        self.assertEqual([(e["command_id"],e["lamp_command"],e["lamp_feedback"],e["mode"])
                          for e in confirmed],[("c7","ON","ON","MANUAL"),("c8","OFF","OFF","MANUAL")])
        self.assertEqual(d.messages[-1]["lamp_command"],"ON")
        self.assertEqual(pairs[-1]["command_id"],"c9")
        self.assertEqual(len([j for j in notices(d, pairs*2) if j["level"]=="INFO"]),2)

    def test_d05_clock_loss(self):
        d=self.fixture()
        d.start()
        d.tick(1,d.command())
        d.tick(2,sync=p.EPOCH+100,lit=True)
        self.assertEqual(d.state.strategy,"BLOCKED")
        self.assertEqual([e["phase"] for e in events(d,"LAMP_ON")],["REQUESTED"])
        self.assertTrue(d.session.unresolved)
        self.assertEqual(d.messages[-1]["lamp_command"],"OFF")

    def test_d06_zero(self):
        d = self.fixture()
        d.tick(0)
        self.assertIsNone(d.messages[-1]["schedule_version"])
        d.tick(1,m.incoming(p.schedule(0)),p.EPOCH)
        self.assertTrue(d.state.accepted)
        for msg in d.messages:
            self.assertEqual(msg["schedule_version"],0)
        d.restart()
        d.tick(0,sync=p.EPOCH+1)
        self.assertEqual(d.messages[-1]["schedule_version"],0)
        d.tick(1,m.incoming(p.schedule(0)))
        self.assertFalse(d.state.accepted)
        d.tick(2,m.incoming(p.schedule(1)))
        self.assertTrue(d.state.accepted)
        self.assertEqual(d.messages[-1]["schedule_version"],1)

    def test_d07_none(self):
        for source in ("NONE","CWA"):
            with self.subTest(source=source):
                a=p.schedule(offset=1)
                a["days"][2].update(calc_valid=False,calc_source=None,calc_sunset=None,
                                    calc_sunrise=None,rise_diff_min=None,set_diff_min=None)
                a["calibration"]["normal_source"]=source
                row,=self.fixture(p.PlannerTests).play(p.tick(0,p.EPOCH,a))
                self.assertEqual(bool(row.ready),source=="CWA")
                self.assertEqual(row.source,"CWA")

    def test_d07_divergence(self):
        missing=p.schedule(4,offset=1)
        missing["days"][2].update(cwa_valid=False,cwa_source=None,cwa_sunset=None,
                                  cwa_sunrise=None,rise_diff_min=None,set_diff_min=None)
        rows=self.fixture(p.PlannerTests).play(
            p.tick(0,p.EPOCH,p.schedule(offset=1)),p.tick(1,lit=True),p.tick(2,update=missing),
            p.tick(3,update=p.schedule(5,offset=1)),p.tick(63),p.tick(123),
            p.tick(124,injected=False),p.tick(125),p.tick(185),p.tick(245))
        self.assertEqual((rows[5].s2,rows[-1].s2),("S0","ON"))

    def test_d07_candidates_to_notification(self):
        d=self.fixture()
        d.tick(0,m.incoming(p.schedule(offset=1)),p.EPOCH,failed=True)
        fault=events(d,"AMBIENT_FAULT")[0]
        self.assertTrue(fault["candidate_s1"])
        self.assertEqual(fault["candidate_s1"]["decision"],"ON")
        self.assertEqual(fault["candidate_s2"]["reason"],"B_UNUSABLE")
        self.assertIn("B_UNUSABLE",notices(d, [fault])[0]["body"])
        self.assertEqual(d.state.strategy,"S0")

    def test_d08_ack_in_flight(self):
        d=self.fixture()
        d.start()
        ack=d.tick(1,d.command(),confirm=False)
        self.assertEqual(d.tick(2,d.command(),lit=True,confirm=False),ack)
        self.assertEqual(d.state.calls,2)
        d.tick(300,lit=True)
        self.assertFalse(d.state.on)

    def test_d08_resync(self):
        d=self.fixture()
        d.start()
        d.tick(1,failed=True)
        d.tick(2,lit=True,failed=True)
        d.tick(3,lit=True,failed=True,online=False)
        d.rx=m.SimulationHost()
        d.rx.cfg["device_boot"]=d.session.cfg["device_boot"]
        d.tick(4,lit=True,failed=True)
        rows=events(d,"AMBIENT_FAULT")
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["event_id"],rows[1]["event_id"])
        self.assertEqual(len(notices(d, rows)),1)
        for t in (5,6,7):
            d.tick(t,lit=True)
        self.assertEqual(events(d,"AMBIENT_FAULT")[-1]["phase"],"RECOVERED")

    def test_d09_switch_and_recovery(self):
        d=self.fixture()
        d.start()
        d.tick(1,d.command("OFF"),failed=True)
        d.tick(301,failed=True)
        d.tick(302,failed=True,lit=True)
        for t in (303,304,305):
            d.tick(t,lit=True)
        rows=events(d,"AMBIENT_FAULT")
        self.assertEqual([e["control_strategy"] for e in rows],["MANUAL","S0","NORMAL"])
        self.assertEqual([e["revision"] for e in rows],[1,2,3])
        self.assertEqual(len({e["event_id"] for e in rows}),1)
        jobs=notices(d, rows*2)
        self.assertEqual(len({j["key"] for j in jobs}),3)
        self.assertEqual(len({j["phase"] for j in jobs}),3)

    def test_d09_no_lamp_change(self):
        d=self.fixture()
        a=p.schedule()
        a["timestamp"]=a["updated_at"]
        noon=p.KEY+43200
        d.tick(0,m.incoming(a),noon)
        d.tick(1,d.command("OFF",now=noon),failed=True)
        d.tick(301,failed=True)
        d.tick(302,failed=True)
        self.assertEqual(d.state.calls,1)
        self.assertEqual(len(notices(d, events(d,"AMBIENT_FAULT"))),2)

    def test_d10_time_reconcile(self):
        d=self.fixture()
        d.tick(0)
        d.tick(1,m.incoming(p.schedule()),p.EPOCH,failed=True)
        for t in (2,3,4):
            d.tick(t,lit=True)
        rows=[x for x in d.log if x["kind"] in ("event","status")]
        job=next(j for j in notices(d, rows) if j["phase"]=="RECOVERED")
        text=json.loads(job["body"])["messages"][0]["text"]
        self.assertIn("其餘未解除項目 無",text)
        self.assertIn("待對帳",text)
        no_status=next(j for j in notices(d, events(d)) if j["phase"]=="RECOVERED")
        self.assertIn("待對帳",no_status["body"])
        self.assertNotIn("其餘未解除項目 時間失效",no_status["body"])
        self.assertFalse(any(e["phase"]=="RECOVERED" for e in events(d,"TIME_FAULT")))

    def test_d08_transport(self):
        subprocess.run(["node","tests/core/reconnect.cjs"],check=True,timeout=10)

    def test_d08_retry(self):
        d=self.fixture()
        d.start()
        ack,=d.tick(1,d.command(),confirm=False)
        d.session.publish_failed(ack["seq"])
        self.assertEqual(d.tick(2,lit=True,confirm=False),[ack])
        self.assertFalse(d.tick(3,lit=True,confirm=False))
        self.assertEqual(d.tick(2+d.session.retry_s,lit=True),[ack])
        self.assertEqual(d.state.calls,2)

    def test_d09_blocked(self):
        d=self.fixture()
        d.start()
        d.tick(1,failed=True)
        d.tick(2,failed=True,lit=True)
        update=p.schedule(4)
        update["days"][2].update(cwa_valid=False,cwa_source=None,cwa_sunset=None,
                                 cwa_sunrise=None,rise_diff_min=None,set_diff_min=None)
        d.tick(3,m.incoming(update),failed=True,lit=True)
        d.tick(4,failed=True)
        rows=events(d,"AMBIENT_FAULT")
        self.assertEqual([e["control_strategy"] for e in rows],["S0","BLOCKED"])
        self.assertEqual([j["level"] for j in notices(d, rows[::-1]+rows)],["CRITICAL"])
        self.assertEqual([j["level"] for j in notices(d, rows*2)],["WARNING","CRITICAL"])

    def test_d10_restart(self):
        subprocess.run(["node","tests/core/pending.cjs"],check=True,timeout=10)
