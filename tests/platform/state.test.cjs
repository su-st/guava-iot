// D_to_C_1222 第 1、3 項：平台狀態函式（燈控卡資料來源）的離線單元測試。
// 直接取 platform.json 的「平台狀態」與「建立命令」函式碼，以 vm 執行，不啟動 Node-RED。
const test = require("node:test"), assert = require("node:assert/strict"), vm = require("node:vm");
const platform = require("../../node-red/platform.json");
const code = name => platform.find(n => n.name === name).func;

function harness() {
    let now = 1_700_000_000_000;
    const store = {}, global = {}, cmdCtx = {};
    const ctx = o => ({ get: k => o[k], set: (k, v) => { o[k] = v; } });
    const DateMock = class extends Date { static now() { return now; } };
    const run = (src, c, msg) => vm.runInNewContext("(function(msg){" + src + "\n})(msg)",
        { msg, context: ctx(c), global: ctx(global), Date: DateMock, JSON, Math, Object, String, Number, Array });
    const h = {
        global, advance: ms => { now += ms; },
        state: msg => { run(code("平台狀態"), store, msg); return store.p; },
        get p() { return store.p; },
        click: op => {                                   // 按鈕 → 建立命令 → 平台狀態
            const out = run(code("建立命令"), cmdCtx, { payload: op });
            h.state(out[1]);
            return out[0] && JSON.parse(out[0].payload);
        },
        msg: (kind, fields, extra = {}) => h.state({ payload: { ok: true, stored: true, retained: false, kind,
            message: { kind, device_id: "esp01", boot_id: "dyn-A", ...fields }, ...extra } }),
        tick: () => h.state({ topic: "tick" }),
    };
    return h;
}

function online(h, seq = 1) {
    h.state({ payload: { ok: true, control: "boot", device_boot: "dyn-A", host_boot: "host-9" } });
    h.msg("status", { seq, online: true });
}

test("可信 boot：宣告前不能送命令；保留狀態不算上線；即時狀態才上線", () => {
    const h = harness();
    assert.equal(h.click("ON"), null);
    assert.equal(h.p.ctl.cmd.stage, "NO_DEVICE");
    h.state({ payload: { ok: true, control: "boot", device_boot: "dyn-A", host_boot: "host-9" } });
    h.msg("status", { seq: 1, online: true }, { retained: true });
    assert.equal(h.global.device_boot, null);
    assert.equal(h.click("ON"), null);
    h.msg("status", { seq: 2, online: true });
    assert.equal(h.global.device_boot, "dyn-A");
    const cmd = h.click("ON");
    assert.equal(cmd.boot_id, "host-9");
    assert.equal(cmd.target_boot_id, "dyn-A");
});

test("ACK、動作、光學分開：ACCEPTED 不判亮，ACK 之後新鮮且一致的回饋才成功；指令中遙測照常更新", () => {
    const h = harness(); online(h);
    h.click("ON");
    h.msg("telemetry", { seq: 2, mode: "AUTO", lamp_command: "OFF", lamp_feedback: "OFF" });
    assert.equal(h.p.ctl.lamp_feedback, "OFF");             // 不凍結
    h.msg("ack", { seq: 3, command_id: h.p.ctl.cmd.command_id, result: "ACCEPTED", reason: "QUEUED",
        mode: "MANUAL", lamp_command: "ON", lamp_feedback: "ON" });
    const c = h.p.ctl.cmd;
    assert.equal(c.stage, "ACCEPTED");
    assert.equal(c.action.lamp_command, "ON");
    assert.equal(c.optical.state, "WAIT");
    assert.equal(c.result, "PENDING");                      // ACK 帶的 lamp_feedback 不算光學確認
    h.msg("telemetry", { seq: 4, mode: "MANUAL", lamp_command: "ON", lamp_feedback: "OFF" });
    assert.equal(c.result, "PENDING");
    h.msg("telemetry", { seq: 5, mode: "MANUAL", lamp_command: "ON", lamp_feedback: "ON" });
    assert.equal(h.p.ctl.cmd.optical.state, "OK");
    assert.equal(h.p.ctl.cmd.result, "OK");
    assert.equal(h.p.ctl.lamp_feedback, "ON");
});

test("已受理 31 秒不變逾時；180 秒無光學確認才判未確認", () => {
    const h = harness(); online(h);
    h.click("ON");
    h.msg("ack", { seq: 2, command_id: h.p.ctl.cmd.command_id, result: "ACCEPTED", reason: "QUEUED",
        mode: "MANUAL", lamp_command: "ON", lamp_feedback: "PENDING" });
    h.advance(31_000); h.tick();
    assert.equal(h.p.ctl.cmd.stage, "ACCEPTED");
    assert.equal(h.p.ctl.cmd.result, "PENDING");
    h.advance(150_000); h.tick();
    assert.equal(h.p.ctl.cmd.result, "UNCONFIRMED");
});

test("亂序：先 seq 15 FAILED/OFF 再 seq 1 ACCEPTED/ON，不逆轉終態與即時狀態", () => {
    const h = harness(); online(h, 0);
    h.click("ON");
    const id = h.p.ctl.cmd.command_id;
    h.msg("ack", { seq: 15, command_id: id, result: "FAILED", reason: "LAMP_FAULT", mode: "MANUAL", lamp_command: "OFF", lamp_feedback: "OFF" });
    h.msg("ack", { seq: 1, command_id: id, result: "ACCEPTED", reason: "QUEUED", mode: "MANUAL", lamp_command: "ON", lamp_feedback: "ON" });
    assert.equal(h.p.ctl.cmd.stage, "FAILED");
    assert.equal(h.p.ctl.cmd.result, "FAIL");
    assert.equal(h.p.ctl.lamp_command, "OFF");
    h.msg("telemetry", { seq: 3, mode: "MANUAL", lamp_command: "ON", lamp_feedback: "ON" });
    assert.equal(h.p.ctl.lamp_feedback, null);              // 舊 seq 遙測只歸檔
    h.msg("status", { seq: 0, online: false });
    assert.equal(h.global.device_boot, "dyn-A");            // 舊狀態不得改回離線
    assert.ok(h.p.archived >= 3);
});

test("ACK 逾時後的遲到 ACK 只歸檔", () => {
    const h = harness(); online(h);
    h.click("OFF");
    h.advance(31_000); h.tick();
    assert.equal(h.p.ctl.cmd.stage, "TIMEOUT");
    h.msg("ack", { seq: 2, command_id: h.p.ctl.cmd.command_id, result: "ACCEPTED", reason: "QUEUED", mode: "MANUAL", lamp_command: "OFF", lamp_feedback: "OFF" });
    assert.equal(h.p.ctl.cmd.stage, "TIMEOUT");
});

test("確認事件以同命令、同開機判定光學結果", () => {
    const h = harness(); online(h);
    h.click("ON");
    const id = h.p.ctl.cmd.command_id;
    h.msg("ack", { seq: 2, command_id: id, result: "ACCEPTED", reason: "QUEUED", mode: "MANUAL", lamp_command: "ON", lamp_feedback: "PENDING" });
    h.msg("event", { seq: 3, event_type: "LAMP_ON", phase: "CONFIRMED", command_id: "other", event_id: "e0", revision: 2, mode: "MANUAL", lamp_command: "ON", lamp_feedback: "ON" });
    assert.equal(h.p.ctl.cmd.result, "PENDING");
    h.msg("event", { seq: 4, event_type: "LAMP_ON", phase: "FAILED", command_id: id, event_id: "e1", revision: 2, mode: "MANUAL", lamp_command: "ON", lamp_feedback: "OFF" });
    assert.equal(h.p.ctl.cmd.optical.state, "FAIL");
    assert.equal(h.p.ctl.cmd.result, "FAIL");
});

test("換代：清除即時狀態，進行中命令作廢，舊開機 ACK 歸檔", () => {
    const h = harness(); online(h);
    h.msg("telemetry", { seq: 2, mode: "AUTO", lamp_command: "ON", lamp_feedback: "ON" });
    h.click("ON");
    const id = h.p.ctl.cmd.command_id;
    h.state({ payload: { ok: true, control: "boot", device_boot: "dyn-B", host_boot: "host-9" } });
    assert.equal(h.p.telemetry, null);
    assert.equal(h.p.ctl.lamp_feedback, null);
    assert.equal(h.global.device_boot, null);
    assert.equal(h.p.cmds[0].stage, "BOOT_CHANGED");
    assert.equal(h.p.cmds[0].result, "FAIL");
    h.msg("ack", { seq: 9, command_id: id, result: "ACCEPTED", reason: "QUEUED", mode: "MANUAL", lamp_command: "ON", lamp_feedback: "ON" });
    assert.equal(h.p.cmds[0].stage, "BOOT_CHANGED");
});

const TH = { unit: "ADC", direction: "BRIGHTER_LOW", on_below: 1100, off_above: 2100, valid_min: 100, valid_max: 4100, version: "c1" };
const tele = (h, seq, x = {}) => h.msg("telemetry", { seq, mode: "AUTO", lamp_command: "OFF", lamp_feedback: "OFF",
    config_version: "c1", ambient_health: "VALID", ambient_raw: 1100, control_strategy: "NORMAL", ...x });
const sched = (h, threshold, config_version = "c1") => h.msg("schedule", { boot_id: "host-9", config_version, threshold });

test("相對亮度：兩種方向換算；缺門檻、版本不同、感測異常、超出範圍都不給數字", () => {
    const h = harness(); online(h);
    tele(h, 2);
    assert.equal(h.p.light.pct, null); assert.match(h.p.light.why, /排程門檻/);
    sched(h, TH);
    assert.equal(h.p.light.pct, 75);                        // 越亮讀值越低：1100 → 75%
    assert.equal(h.p.light.on, 25); assert.equal(h.p.light.off, 50);
    tele(h, 3, { ambient_raw: 4100 }); assert.equal(h.p.light.pct, 0);
    tele(h, 4, { ambient_raw: 100 }); assert.equal(h.p.light.pct, 100);
    for (const [i, x] of [{ ambient_raw: 20 }, { ambient_raw: 4200 }, { ambient_raw: null }, { ambient_raw: null, ambient_health: "MISSING" }, { ambient_health: "SUSPECT" }, { config_version: "c2" }].entries()) {
        tele(h, 5 + i, x); assert.equal(h.p.light.pct, null); assert.ok(h.p.light.why);
    }
    sched(h, { ...TH, direction: "BRIGHTER_HIGH" });
    tele(h, 20); assert.equal(h.p.light.pct, 25);
});

test("手動租期：開燈與關燈秒數不同；剩餘時間在返回自動後清除", () => {
    const h = harness(); online(h); tele(h, 2);
    const sec = c => (Date.parse(c.lease_until) - Date.parse(c.timestamp)) / 1000;
    const on = h.click("ON");
    assert.equal(sec(on), 300);
    assert.equal(h.p.ctl.lease, null);                      // 未受理前不倒數
    h.msg("ack", { seq: 3, command_id: on.command_id, result: "APPLIED", reason: "TARGET_SET", mode: "MANUAL", lamp_command: "ON", lamp_feedback: "PENDING" });
    assert.equal(h.p.ctl.lease, Date.parse(on.lease_until));
    tele(h, 4, { mode: "AUTO" });
    assert.equal(h.p.ctl.lease, null);
    h.advance(1000); assert.equal(sec(h.click("OFF")), 600);
    h.advance(1000); assert.equal(h.click("AUTO").lease_until, null);
});

test("開燈按鈕提示：離線、鎖定、感測異常、手動關燈中；拒絕原因有中文", () => {
    const h = harness();
    h.state({ payload: { ok: true, control: "boot", device_boot: "dyn-A", host_boot: "host-9" } });
    assert.match(h.p.ctl.onBlock, /離線/);
    h.msg("status", { seq: 1, online: true });
    tele(h, 2); assert.equal(h.p.ctl.onBlock, "");
    tele(h, 3, { control_strategy: "BLOCKED" }); assert.match(h.p.ctl.onBlock, /安全鎖定/);
    tele(h, 4, { ambient_health: "MISSING" }); assert.match(h.p.ctl.onBlock, /環境光/);
    tele(h, 5, { mode: "MANUAL" }); assert.match(h.p.ctl.onBlock, /返回自動/);
    const ack = require("../../node-red/reasons.json").ack;
    let seq = 10;
    for (const code of ["MANUAL_DISABLED", "NOT_NIGHT", "LEASE_LIMIT", "AMBIENT_FAULT", "MANUAL_OFF_ACTIVE", "SAFETY_LOCK", "TIME",
        "NO_SCHEDULE", "DRIVER", "LEDGER_FULL", "SEQUENCE", "ID_CONFLICT", "POLICY"]) {
        h.advance(1000);
        const c = h.click("ON");
        h.msg("ack", { seq: seq++, command_id: c.command_id, result: "REJECTED", reason: code, mode: "AUTO", lamp_command: "OFF", lamp_feedback: "OFF" });
        assert.equal(h.p.ctl.cmd.reasonText, ack[code] + "（" + code + "）");
    }
});

test("事件觸發原因取第 1 版，不被光學結果蓋掉；沒收到第 1 版就是未知", () => {
    const h = harness(); online(h);
    const ev = (seq, revision, phase, decision_reason, id = "e1") => h.msg("event", { seq, event_id: id, revision, phase, decision_reason,
        event_type: "LAMP_OFF", severity: "INFO", command_id: null, mode: "AUTO", lamp_command: "OFF", lamp_feedback: "OFF" });
    ev(2, 1, "REQUESTED", "MANUAL_ENDED"); ev(3, 2, "CONFIRMED", "OPTICAL_MATCH");
    assert.equal(h.p.events.length, 1);
    assert.equal(h.p.events[0].trigger, "手動（返回自動）");
    assert.equal(h.p.events[0].phase, "CONFIRMED");
    ev(4, 2, "CONFIRMED", "OPTICAL_MATCH", "e2");
    assert.equal(h.p.events[0].trigger, null);
});
