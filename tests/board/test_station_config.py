"""本機組態反例。只在記憶體產生替身，不連線。"""
import unittest
import json
import tempfile
from pathlib import Path
from tools import station_read as s


def fixture(now):
    cfg=json.loads(s.TEMPLATE.read_text("utf8"))
    cfg.update(isolated=True,efuse_hex="010203040506",profile=9,adc_ms=1000,dht_ms=2500,
               adc_age=3000,dht_age=6000,gap_s=4,recovery_samples=2,
               feedback_timeout=4,feedback_age=2,ttl=30,lease=600,clock_ttl=300,max_jump=2,
               earliest=now-60,latest=now+3600,client_id="isolated",host_boot="bench-fixture",
               broker="mqtt://192.168.1.2:1884",ntp="example.invalid",user="synthetic")
    for k in ("ssid","wifi_pass","password"):
        cfg[k]="offline-" + k
    return cfg


class Config(unittest.TestCase):
    def test_gate(self):
        now=1800000000
        good=fixture(now)
        s.validate(good,now)
        self.assertNotIn(good["wifi_pass"],s.header(good))
        for key,v in [("isolated",False),("profile",0),("device_id","other"),("mode","station_rgb"),
                      ("gpio",dict(good["gpio"],lamp=18)),("efuse_hex","0"*12),("adc_ms",0),
                      ("host_boot","host-1"),("source","replay"),("host_boot","sim-01"),
                      ("broker","mqtt://192.168.1.2:1883"),("broker","mqtt://127.0.0.1:1884"),
                      ("password",""),("ssid",""),("ttl",61),("lease",901),("max_jump",-1),
                      ("earliest",now+1),("latest",now),("dht_ms",2499),("adc_age",500),
                      ("recovery_samples",1),("unexpected",True)]:
            with self.subTest(key=key),self.assertRaises(ValueError):
                s.validate(dict(good,**{key:v}),now)

    def test_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            a,b=Path(tmp)/"a",Path(tmp)/"b"
            a.write_bytes(bytes(4194304))
            b.write_bytes(bytes(4194304))
            for other in (a,b):
                with self.assertRaises(ValueError):
                    s.backup(a,other)
            a.write_bytes(b"\xff"*4194304)
            self.assertRaises(ValueError,s.backup,a,b)
            b.write_bytes(a.read_bytes())
            self.assertEqual(s.backup(a,b),s.digest(a))
            b.write_bytes(b"short")
            with self.assertRaises(ValueError):
                s.backup(a,b)


if __name__=="__main__":
    unittest.main()
