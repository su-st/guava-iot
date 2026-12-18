from copy import deepcopy
import unittest
from jsonschema import ValidationError
from contracts.v1.validate import BASE, Receiver, SIM, VALIDATOR, encode, load, time

def get(k):
    return load(BASE / "examples/valid" / (k+".json"))

class Boundaries(unittest.TestCase):
    def test_each_day_field(self):
        s = get("schedule")
        for name in s["days"][0]:
            with self.subTest(name=name):
                broken = deepcopy(s)
                del broken["days"][0][name]
                with self.assertRaises(ValidationError):
                    VALIDATOR.validate(broken)

    def test_invalid(self):
        for k,patch in [
            ("status",dict(time_valid=False)),
            ("command",dict(operation="AUTO")),
            ("command",dict(operation="ON",lease_until=None)),
            ("telemetry",dict(ambient_raw=None)),
            ("telemetry",dict(lux_model_version="unverified")),
            ("telemetry",dict(time_valid=False,timestamp=None)),
            ("event",dict(recovered_at=SIM["now"])),
            ("event",dict(phase="RECOVERED",revision=1,severity="RECOVERY",recovered_at=SIM["now"]))]:
            with self.subTest(kind=k,patch=patch), self.assertRaises(ValidationError):
                VALIDATOR.validate(dict(get(k),**patch))

    def test_partial_schedule(self):
        for key in ("calc","cwa"):
            m = get("schedule")
            for d in m["days"]:
                d.update(rise_diff_min=None,set_diff_min=None)
                d[key+"_valid"]=False
                for suffix in ("source","sunrise","sunset"):
                    d[key+"_"+suffix]=None
            m["calibration"]["normal_source"]="FIELD" if key=="cwa" else "CWA"
            r=Receiver()
            r.accept(encode(m),r.topic("schedule"),time(SIM["now"]))

    def test_recovery(self):
        r=Receiver()
        m=dict(get("event"),event_type="AMBIENT_FAULT",phase="DEGRADED",severity="WARNING",revision=1)
        r.accept(encode(m),r.topic("event"),time(SIM["now"]))
        m.update(phase="RECOVERED",severity="RECOVERY",revision=2,recovered_at=SIM["now"])
        r.accept(encode(m),r.topic("event"),time(SIM["now"]))
        with self.assertRaisesRegex(ValueError,"revision"):
            r.accept(encode(dict(m,revision=3)),r.topic("event"),time(SIM["now"]))
