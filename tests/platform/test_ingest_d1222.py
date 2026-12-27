"""D_to_C_1222 第 2、4 項回歸：實收 retain 旗標全程保留、Receiver 只在提交成功後前進、
燈具確認與回饋矛盾拒收、seq 超出 SQLite 範圍隔離，以及可信 boot 設定注入（第 1 項）。"""
import base64, copy, json, os, sqlite3, subprocess, sys, tempfile, unittest, importlib.util
from pathlib import Path
from contracts.v1.validate import BASE, SIM, Receiver, encode, load, time

spec = importlib.util.spec_from_file_location("ingest", "node-red/storage/ingest.py")
ingest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ingest)

NOW = time(SIM["now"])
UNSET = object()


def line(topic, raw, retained=UNSET):
    env = {"topic": topic, "b64": base64.b64encode(raw).decode()}
    if retained is not UNSET:
        env["retained"] = retained
    return json.dumps(env)


def example(kind):
    return load(BASE / "examples/valid" / (kind + ".json"))


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = ingest.connect(Path(self.tmp.name) / "t.sqlite")
        self.r = Receiver()

    def tearDown(self):
        self.db.close()
        self.tmp.cleanup()

    def send(self, m, retained=False, kind=None):
        raw = m if isinstance(m, bytes) else encode(m)
        return ingest.handle(self.db, self.r, line(self.r.topic(kind or m["kind"]), raw, retained), NOW)

    def count(self, table, where="1"):
        return self.db.execute(f"SELECT count(*) FROM {table} WHERE {where}").fetchone()[0]


class RetainFlag(Base):
    def test_flag_kept_in_result(self):
        for flag in (False, True):
            out = self.send(example("status"), retained=flag)
            self.assertIs(out["retained"], flag, out)

    def test_unknown_flag_is_none_not_false(self):
        out = ingest.handle(self.db, self.r, line(self.r.topic("status"), encode(example("status"))), NOW)
        self.assertTrue(out["ok"], out)
        self.assertIsNone(out["retained"])
        for bad in ("false", 0, None):
            m = example("telemetry"); m["seq"] += 10 + [ "false", 0, None ].index(bad)
            out = ingest.handle(self.db, self.r, line(self.r.topic("telemetry"), encode(m), bad), NOW)
            self.assertIsNone(out["retained"], (bad, out))

    def test_event_only_explicit_false(self):
        ev = example("event")
        for flag in (True, UNSET, "false", None, 0):
            with self.subTest(flag=flag):
                raw = encode(ev)
                out = ingest.handle(self.db, self.r, line(self.r.topic("event"), raw, flag), NOW)
                self.assertEqual((out["ok"], out["reason"]), (False, "retained"), out)
        self.assertEqual(self.count("messages"), 0)
        # 先前的保留／未知不得占用事件鍵：之後的即時原件要能入庫
        out = self.send(ev, retained=False)
        self.assertEqual((out["ok"], out["stored"], out["retained"]), (True, True, False), out)

    def test_retained_then_live_event(self):
        ev = example("event")
        self.assertFalse(self.send(ev, retained=True)["ok"])
        out = self.send(ev, retained=False)
        self.assertTrue(out["ok"] and out["stored"], out)

    def test_live_event_twice_stored_then_duplicate(self):
        ev = example("event")
        a, b = self.send(ev), self.send(ev)
        self.assertEqual((a["stored"], b["stored"]), (True, False))
        self.assertEqual(self.count("messages"), 1)

    def test_status_retained_is_history_snapshot(self):
        st = example("status")
        a = self.send(st, retained=True)
        self.assertTrue(a["ok"] and a["stored"], a)
        self.assertIs(a["retained"], True)
        b = self.send(st, retained=False)  # 同內容的即時狀態：已存，但仍標明是新鮮的
        self.assertEqual((b["ok"], b["stored"], b["retained"]), (True, False, False), b)
        row = self.db.execute("SELECT retained FROM messages WHERE kind='status'").fetchone()
        self.assertEqual(row[0], 1)

    def test_command_unknown_flag_rejected(self):
        out = ingest.handle(self.db, self.r, line(self.r.topic("command"), encode(example("command"))), NOW)
        self.assertEqual((out["ok"], out["reason"]), (False, "retained"))


class CommitThenAdvance(Base):
    def test_event_conflict_then_new_seq(self):
        ev = example("event")
        self.assertTrue(self.send(ev)["stored"])
        other = copy.deepcopy(ev); other["event_id"] = "esp01-sim-01-8"
        out = self.send(other)                 # 同 seq 不同 event_id：資料庫衝突
        self.assertEqual((out["ok"], out["reason"]), (False, "conflict"), out)
        other["seq"] = ev["seq"] + 1           # 改新 seq 後同一事件要能入庫，不能被當成修訂倒退
        out = self.send(other)
        self.assertTrue(out["ok"] and out["stored"], out)

    def test_confirmed_with_wrong_feedback_then_correct(self):
        ev = example("event")
        bad = copy.deepcopy(ev); bad["lamp_feedback"] = "OFF"
        out = self.send(bad)
        self.assertEqual((out["ok"], out["reason"]), (False, "feedback"), out)
        out = self.send(ev)                    # 正確的同一版要能入庫
        self.assertTrue(out["ok"] and out["stored"], out)

    def test_command_conflict_does_not_burn_seq(self):
        cmd = example("command")
        self.assertTrue(self.send(cmd)["stored"])
        other = copy.deepcopy(cmd); other["command_id"] = "c-other"; other["command_seq"] += 1
        out = self.send(other)                 # 同 seq（裝置序號）衝突
        self.assertEqual(out["reason"], "conflict")
        other["seq"] += 1
        self.assertTrue(self.send(other)["stored"])

    def test_seq_out_of_range_isolated(self):
        t = example("telemetry")
        big = copy.deepcopy(t); big["seq"] = 2 ** 63
        out = self.send(big)
        self.assertEqual((out["ok"], out["reason"]), (False, "seq_range"), out)
        self.assertEqual(self.count("rejects", "reason='seq_range'"), 1)
        self.assertTrue(self.send(t)["stored"])   # 下一筆照常處理

    def test_event_seq_out_of_range_does_not_take_event_key(self):
        ev = example("event")
        big = copy.deepcopy(ev); big["seq"] = 2 ** 63
        self.assertEqual(self.send(big)["reason"], "seq_range")
        self.assertTrue(self.send(ev)["stored"])


class NotifyLedger(Base):
    def job(self, **kw):
        p = {"key": '["esp01","esp01-sim-01-7","CONFIRMED","mock"]', "event_id": "esp01-sim-01-7",
             "phase": "CONFIRMED", "mqtt_phase": "CONFIRMED", "level": "INFO", "recipient_alias": "mock",
             "revision": 2, "event_type": "LAMP_ON", "status": "MOCK_ONLY", "outcome": "PENDING",
             "attempts": [], "retry_key": "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed", "created": 1, "text": "x"}
        p.update(kw)
        return json.dumps({"notify": p})

    def test_result_upserted_by_retry_key_and_joinable(self):
        self.send(example("event"))
        out = ingest.handle(self.db, self.r, self.job(), NOW)
        self.assertEqual((out["ok"], out["control"]), (True, "notify"), out)
        att = [{"at": 2, "status": 500}, {"at": 3, "status": 200}]
        out = ingest.handle(self.db, self.r, self.job(outcome="API_ACCEPTED", attempts=att), NOW)
        self.assertEqual(out["outcome"], "API_ACCEPTED")
        rows = self.db.execute(
            "SELECT n.outcome, n.level, n.retry_key, json_array_length(n.attempts), e.seq FROM notifications n "
            "JOIN event_steps e ON json_extract(e.body,'$.event_id')=n.event_id "
            "AND json_extract(e.body,'$.revision')=n.revision").fetchall()
        self.assertEqual(rows, [("API_ACCEPTED", "INFO", "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed", 2, 2)])

    def test_old_subflow_payload(self):
        p = {"status": "MOCK_ONLY", "key": '["esp01","e1","FAILED","mock"]'}
        out = ingest.handle(self.db, self.r, json.dumps({"notify": p}), NOW)
        self.assertTrue(out["ok"], out)
        self.assertEqual(self.count("notifications", "event_id='e1' AND phase='FAILED'"), 1)

    def test_bad_notify_rejected(self):
        for p in (None, {}, {"event_id": "e"}, {"key": "nope", "status": "X"}):
            self.assertFalse(ingest.handle(self.db, self.r, json.dumps({"notify": p}), NOW)["ok"], p)
        self.assertEqual(self.count("notifications"), 0)


class TrustedBoot(unittest.TestCase):
    def test_boot_file_and_reload(self):
        with tempfile.TemporaryDirectory() as d:
            boot = Path(d) / "boot.json"
            boot.write_text(json.dumps({"device_boot": "dyn-A", "host_boot": "host-9"}), encoding="utf8")
            t = example("telemetry"); t["boot_id"] = "dyn-A"
            old = example("telemetry")            # sim-01：不是約定的 boot
            lines = [line("guava/sim/esp01/telemetry", encode(t), False),
                     line("guava/sim/esp01/telemetry", encode(old), False)]
            p = subprocess.run([sys.executable, "node-red/storage/ingest.py", "--db", str(Path(d) / "x.sqlite"),
                                "--boot-file", str(boot)], input="\n".join(lines) + "\n", capture_output=True,
                               text=True, encoding="utf8", timeout=60, env={**os.environ, "PYTHONPATH": "."})
            self.assertEqual(p.returncode, 0, p.stderr)
            outs = [json.loads(x) for x in p.stdout.splitlines()]
            self.assertEqual(outs[0]["control"], "boot")
            self.assertEqual((outs[0]["device_boot"], outs[0]["host_boot"]), ("dyn-A", "host-9"))
            self.assertTrue(outs[1]["ok"], outs[1])
            self.assertEqual((outs[2]["ok"], outs[2]["reason"]), (False, "boot"))

    def test_reload_resets_receiver(self):
        with tempfile.TemporaryDirectory() as d:
            boot = Path(d) / "boot.json"
            boot.write_text(json.dumps({"device_boot": "A", "host_boot": "h"}), encoding="utf8")
            src = ingest.BootSource(boot)
            r1, changed = src.receiver()
            self.assertTrue(changed)
            self.assertEqual(r1.cfg["device_boot"], "A")
            self.assertEqual(src.receiver(), (r1, False))
            os.utime(boot, None)
            boot.write_text(json.dumps({"device_boot": "B", "host_boot": "h"}), encoding="utf8")
            st = boot.stat(); os.utime(boot, (st.st_atime, st.st_mtime + 5))
            r2, changed = src.receiver()
            self.assertTrue(changed)
            self.assertIsNot(r1, r2)
            self.assertEqual(r2.cfg["device_boot"], "B")

    def test_bad_boot_file_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            boot = Path(d) / "boot.json"
            for bad in ("{}", '{"device_boot": "", "host_boot": "h"}', '{"device_boot": 3, "host_boot": "h"}', "nope"):
                boot.write_text(bad, encoding="utf8")
                with self.assertRaises(ValueError):
                    ingest.BootSource(boot).receiver()


if __name__ == "__main__":
    unittest.main()
