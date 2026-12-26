"""合成封包只用於記憶體測試，禁止發布。"""
import unittest
from datetime import timedelta
from contracts.v1.validate import BASE, SIM, LIMITS, Receiver, time, encode, load

CFG=dict(SIM,data_source="measured",host_boot="test-host",device_boot="test-device")
NOW=time(SIM["now"])
def sample(k): return load(BASE/f"examples/measured/{k}.json")

class Measured(unittest.TestCase):
    def send(self,m,retain=False,rx=None,topic=None,now=NOW):
        return (rx or Receiver(CFG)).accept(encode(m),topic or "guava/esp01/"+m["kind"],now,retain)

    def test_routes(self):
        for k in LIMITS:
            m=sample(k)
            self.assertEqual(self.send(m),m)
            for source,prefix in [("simulation","sim"),("replay","replay")]:
                with self.assertRaises(ValueError): self.send(dict(m,data_source=source))
                with self.assertRaises(ValueError): self.send(m,topic=f"guava/{prefix}/esp01/{k}")
                with self.assertRaises(ValueError): self.send(m,rx=Receiver(dict(CFG,data_source=source)))
            for change in [dict(device_id="esp02"),dict(boot_id="other")]:
                with self.assertRaises(ValueError): self.send(dict(m,**change))

    def test_boot(self):
        for d,h in [("","h"),("d",""),("same","same"),("sim-01","host-1")]:
            with self.assertRaises(ValueError):
                self.send(dict(sample("status"),boot_id=d or "a"),rx=Receiver(dict(CFG,device_boot=d,host_boot=h)))
    def test_live(self):
        for k in ("command","event"):
            m=sample(k)
            for flag in [True,None,0,"false"]:
                with self.assertRaises(ValueError): self.send(m,flag)
            with self.assertRaises(ValueError):
                Receiver(CFG).accept(encode(m),"guava/esp01/"+k,NOW)
            rx=Receiver(CFG)
            self.send(m,False,rx)
            with self.assertRaises(ValueError): self.send(m,False,rx)
        with self.assertRaises(ValueError): self.send(dict(sample("command"),target_boot_id="old"))
        for k in ("command","schedule"):
            with self.assertRaises(ValueError): self.send(sample(k),now=NOW+timedelta(days=4))

    def test_schedule(self):
        m=sample("schedule")
        for bad in [dict(m,source="SIMULATION"),dict(m,source="FIELD"),dict(m,config_version="sim-c1",
                     threshold=dict(m["threshold"],version="sim-c1"))]:
            with self.assertRaises(ValueError): self.send(bad)
        self.send(m,True)
