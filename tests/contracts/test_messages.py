import unittest
from jsonschema import ValidationError
from contracts.v1.validate import BASE, SIM, Receiver, VALIDATOR, load, encode, time

EX = BASE / "examples"
NOW = time(SIM["now"])
def example(k):
    return load(EX / "valid" / (k+".json"))

class Messages(unittest.TestCase):
    def test_valid(self):
        for k in ("telemetry","event","schedule","status","command","ack"):
            m = example(k)
            r = Receiver()
            self.assertEqual(r.accept(encode(m),r.topic(k),NOW),m)
            print(k, len(encode(m)), "bytes")
        m = dict(example("command"), operation="AUTO", lease_until=None)
        VALIDATOR.validate(m)
        VALIDATOR.validate(dict(example("status"),time_valid=False,timestamp=None))
        VALIDATOR.validate(dict(example("telemetry"),lux_estimate_valid=True,
             ambient_lux_estimated=0,lux_model_version="test",lux_reference_type="simulation"))

    def test_invalid(self):
        for layer,minimum in (("schema",14),("semantic",6)):
            files = list((EX/"invalid"/layer).glob("*.json"))
            self.assertGreaterEqual(len(files),minimum)
            for p in files:
                with self.subTest(case=p.stem):
                    m = load(p)
                    if layer == "schema":
                        with self.assertRaises(ValidationError):
                            VALIDATOR.validate(m)
                    else:
                        VALIDATOR.validate(m)
                        r = Receiver()
                        with self.assertRaisesRegex(ValueError,p.stem):
                            r.accept(encode(m),r.topic(m["kind"]),NOW)

    def test_state(self):
        for kind in ("command","schedule","event"):
            r = Receiver()
            raw = encode(example(kind))
            r.accept(raw,r.topic(kind),NOW)
            with self.assertRaises(ValueError):
                r.accept(raw,r.topic(kind),NOW)
        r = Receiver()
        m = example("command")
        for patch in [dict(boot_id="wrong"),dict(lease_until="2026-12-23T00:00:00+08:00")]:
            with self.assertRaises(ValueError):
                r.accept(encode(dict(m,**patch)),r.topic("command"),NOW)
        with self.assertRaises(ValueError):
            r.accept(encode(m),"guava/esp01/command",NOW)
        with self.assertRaises(ValueError):
            r.accept(encode(m),r.topic("command"),NOW,True)

    def test_bytes(self):
        r = Receiver()
        m = dict(example("event"),basis="光"*800)
        r.accept(encode(m),r.topic("event"),NOW)
        print("event stress",len(encode(m)))
        with self.assertRaisesRegex(ValueError,"size"):
            r.accept(encode(dict(m,basis="光"*1500)),r.topic("event"),NOW)
