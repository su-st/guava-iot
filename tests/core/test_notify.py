"""沿用第三批 Mock、時鐘及契約驗證器，送入記憶體內的 Node-RED。"""
import json
import subprocess
import unittest

import test_mqtt
from contracts.v1.validate import encode


class NotifyTests(unittest.TestCase):
    def test_mock_to_line(self):
        sim = test_mqtt.MqttTests()
        self.addCleanup(sim.doCleanups)
        sim.setUp()
        sim.start()
        sim.tick(1, failed=True)
        sim.tick(2, failed=True, lit=True)
        sim.tick(3, lit=True)
        sim.tick(4, lit=True)
        self.assertTrue(sim.state.on)
        self.assertTrue(sim.session.active)
        sim.tick(5, lit=True)
        sim.tick(6, sim.command("OFF"), lit=True)
        sim.tick(7)
        sim.tick(8, sim.command("AUTO",8))
        sim.tick(9, sim.command("ON",9))
        sim.tick(13)
        events = [m for m in sim.log if m["kind"] == "event"]
        self.assertEqual([e["event_type"] for e in events if e["phase"]=="FAILED"],
                         ["LAMP_ON","LAMP_FAULT"])
        result = subprocess.check_output(["node","tests/core/notify.cjs",sim.rx.cfg["device_boot"]], input=encode(events), timeout=22)
        notices = json.loads(result)
        self.assertCountEqual([x["level"] for x in notices], ["WARNING","INFO","RECOVERY","INFO","CRITICAL"])
        self.assertEqual(len({x["retry_key"] for x in notices}),5)
        critical = next(x for x in notices if x["level"]=="CRITICAL")
        self.assertIn("開燈未獲確認",critical["detail"])
        self.assertEqual(critical["command_id"],"c9")
        opened, closed = [next(x for x in notices if x["level"]==level)
                          for level in ("WARNING","RECOVERY")]
        self.assertEqual(opened["event_id"],closed["event_id"])
        self.assertIn("氣象署 S0",opened["detail"])
        self.assertIn("持續 4 秒",closed["detail"])
        self.assertIn("AUTO/S0 → AUTO/NORMAL",closed["detail"])
        for action in ("開燈","關燈"):
            self.assertTrue(any(action+"已由光學回饋確認" in x["detail"] for x in notices))

    def test_policy_and_retry(self):
        subprocess.run(["node","--test","tests/core/line.test.cjs"],check=True,timeout=15)
