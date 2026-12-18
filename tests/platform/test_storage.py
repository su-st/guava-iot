import csv, json, tempfile, unittest, importlib.util
from pathlib import Path
from sunset.daily import generate
from contracts.v1.validate import BASE, VALIDATOR

spec=importlib.util.spec_from_file_location("demo","node-red/storage/demo.py")
demo=importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)

class Storage(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)
            self.assertEqual(demo.demo(path),6)
            self.assertEqual(demo.demo(path),6)
            with (path/"messages.csv").open(encoding="utf8",newline="") as f:
                rows=list(csv.DictReader(f))
            self.assertEqual(len(rows),6)
            for row in rows:
                m=json.loads(row["body"])
                VALIDATOR.validate(m)
                self.assertEqual(m["data_source"],"simulation")
                if m["kind"]=="schedule":
                    self.assertEqual(m,generate(BASE/"examples/valid/schedule.json"))
