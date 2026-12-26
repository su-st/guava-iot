"""C 模擬裝置：以假時鐘跑過每個情境，所有輸出都要通過 D 的契約；拒絕原因、租期到期與模擬排程行為正確。"""
import json, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from contracts.v1.validate import SIM, Receiver, time

RUN = r"""
const vm = require('node:vm'), nodes = require('./node-red/platform.json');
const code = n => nodes.find(x => x.name === n).func;
let now = Date.parse('2026-12-22T20:00:00+08:00'), jobs = []; const store = {}, out = [];
const D = class extends Date { constructor(...a) { super(...(a.length ? a : [now])); } static now() { return now; } };
const box = { Date: D, JSON, Math, Object, String, Number, setTimeout: (f, ms) => jobs.push([now + ms, f]),
    context: { get: k => store[k], set: (k, v) => { store[k] = v; } }, node: { send: m => out.push({ now, ...m }) } };
const call = (n, msg) => vm.runInNewContext('(function(msg){' + code(n) + '\n})(msg)', { ...box, msg });
const run = s => { for (let i = 0; i < s; i++) { now += 1000; const due = jobs.filter(j => j[0] <= now); jobs = jobs.filter(j => j[0] > now); due.forEach(j => j[1]());
    if (now % 10000 === 0) call('模擬 ESP32', { topic: 'tick' }); } };
let k = 0;
const cmd = (operation, lease) => { const iso = d => new Date(d + 8 * 3600e3).toISOString().slice(0, 19) + '+08:00';
    call('模擬 ESP32', { payload: JSON.stringify({ kind: 'command', command_id: 'c' + (++k), operation, target_boot_id: 'sim-01', timestamp: iso(now), lease_until: lease ? iso(now + lease * 1000) : null }) }); run(5); };
const scene = x => { call('模擬 ESP32', { topic: 'scene', payload: x }); run(5); };
out.push({ now, ...call('產生模擬排程', {}) });
call('模擬 ESP32', { topic: 'online' }); run(10);
cmd('ON', 300); run(320); cmd('OFF', 600); cmd('ON', 300); cmd('AUTO'); cmd('ON', 301); cmd('ON', 300);
scene('fault'); cmd('ON', 300); scene('night'); run(30); scene('day'); cmd('ON', 300); scene('fault'); scene('locked'); cmd('OFF', 600); scene('disabled'); cmd('ON', 300); run(40);
process.stdout.write(JSON.stringify(out));
"""


class SimDevice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        p = subprocess.run(["node", "-e", RUN], cwd=ROOT, capture_output=True, text=True, encoding="utf8")
        assert p.returncode == 0, p.stderr
        cls.out = json.loads(p.stdout)
        cls.msgs = [json.loads(o["payload"]) for o in cls.out]

    def test_all_messages_pass_contract(self):
        rx = Receiver(SIM)
        for o, m in zip(self.out, self.msgs):
            with self.subTest(kind=m["kind"], scene=m.get("decision_reason"), phase=m.get("phase")):
                rx.accept(o["payload"].encode(), o["topic"], time(m["timestamp"]), False)

    def test_reject_reasons(self):
        got = [m["reason"] for m in self.msgs if m["kind"] == "ack" and m["result"] == "REJECTED"]
        self.assertEqual(got, ["MANUAL_OFF_ACTIVE", "LEASE_LIMIT", "AMBIENT_FAULT", "NOT_NIGHT", "SAFETY_LOCK", "MANUAL_DISABLED"])

    def test_lease_expiry_returns_to_auto_then_relights(self):
        ev = [(m["event_type"], m["decision_reason"]) for m in self.msgs if m["kind"] == "event" and m["revision"] == 1]
        self.assertEqual(ev[:2], [("LAMP_OFF", "MANUAL_ENDED"), ("LAMP_ON", "DARK_CONFIRMED")])  # 原本就亮：手動開燈沒有事件


if __name__ == "__main__":
    unittest.main()
