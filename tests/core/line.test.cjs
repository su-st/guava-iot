'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {randomUUID}=require('node:crypto');
const {register}=require('../../node-red/notify/policy.cjs');
const {mockLine,attempt,requestFor}=require('../../node-red/notify/line.cjs');
const {delays}=require('../../node-red/notify/build.cjs');
const base=require('../../contracts/v1/examples/valid/event.json');
const cfg=require('../../config/simulation.json');
const topic='guava/sim/esp01/event';
const fault={...base,event_type:'AMBIENT_FAULT',event_id:'a',phase:'DEGRADED',severity:'WARNING',
    ambient_health:'INVALID',control_strategy:'S0',basis:'CWA',action:'S0',revision:1,
    decision_reason:'AMBIENT_UNAVAILABLE'};
const recovery={...base,event_type:'AMBIENT_FAULT',event_id:'a',phase:'RECOVERED',severity:'RECOVERY',
    recovered_at:base.timestamp,revision:2,decision_reason:'CLEARED'};
const empty=()=>({incidents:{},jobs:{}});
const add=(s,m=fault,route=topic)=>register(s,route,m,cfg,randomUUID,0,false);
const text=j=>JSON.parse(j.body).messages[0].text;

test('J02 保留事件或不明旗標不可建案、發送或取消待送工作',()=>{
    const s=empty();
    for(const flag of [true,undefined,null,'false',0]) {
        assert(!register(s,topic,base,cfg,randomUUID,0,flag).job);
        assert.deepEqual(s,empty());
    }
    const {job}=add(s);
    assert(!register(s,topic,recovery,cfg,randomUUID,1,true).job);
    assert.equal(job.outcome,'PENDING');
    assert.equal(add(s,recovery).job.level,'RECOVERY');
    assert.equal(job.outcome,'SUPERSEDED');
    assert(!add(s,recovery).job);
});

test('失時案件只以同次開機的較新即時狀態對帳，保留待查證據',()=>{
    const s=empty();
    const {job}=add(s,{...fault,seq:5,event_type:'TIME_FAULT',phase:'FAILED',
        time_valid:false,timestamp:null,started_at:null,control_strategy:'BLOCKED',lamp_command:'OFF'});
    const update=(patch,retain=false)=>register(s,'guava/sim/esp01/status',
        {...require('../../contracts/v1/examples/valid/status.json'),seq:6,...patch},cfg,randomUUID,0,retain);
    update({},true);
    for (const patch of [{seq:4},{online:false},{boot_id:'old'},{time_valid:false}]) update(patch);
    assert.equal(s.status,undefined);
    update({active_event_ids:['a']});
    update({seq:5});
    assert.equal(job.outcome,'PENDING');
    update({seq:7});
    assert.equal(job.outcome,'SUPERSEDED');
    assert.equal(s.incidents[job.incident].unresolved,true);
    assert.equal(Object.keys(s.jobs).length,1);
});

test('拒絕非模擬來源、錯誤路由、不同開機及不可信恢復',()=>{
    const s=empty();
    for(const bad of [{data_source:'measured'},{data_source:'replay'},{site_id:'other'},
        {device_id:'wrong'},{boot_id:'prior'},{phase:'SUSPECT'},{revision:0},{notification_status:'SENT'}])
        assert(!add(s,{...fault,...bad}).job);
    assert(!add(s,fault,'guava/esp01/event').job);
    assert.deepEqual(s,empty());
    const outOfOrder=empty();
    assert.equal(add(outOfOrder,recovery).reason,'RECONCILE');
    assert.equal(add(outOfOrder,fault).reason,'STALE');
    assert.equal(add(s,{...fault,ambient_health:'SUSPECT'}).reason,'SUSPECT');
    add(s);
    for(const recovered_at of [null,'2026-12-22T17:31:00+08:00','2026-12-22T17:20:00+08:00'])
        assert(!add(s,{...recovery,recovered_at}).job);
    assert(add(s,recovery).job);
});

test('同輪動作失敗與燈具保護鎖只報一次，獨立錯誤仍須通知',()=>{
    const s=empty();
    const failure={...base,phase:'FAILED',seq:8,lamp_command:'OFF',
        lamp_feedback:'OFF',decision_reason:'FEEDBACK_MISMATCH'};
    const first=add(s,failure).job;
    const alarm={...failure,event_type:'LAMP_FAULT',event_id:'lock',revision:1,seq:9};
    assert.equal(add(s,alarm).reason,'MERGED');
    assert.equal(Object.keys(s.jobs).length,1);
    assert.equal(Object.values(s.incidents).find(x=>x.type==='LAMP_FAULT').mergedInto,first.key);
    assert(add(s,{...alarm,event_id:'another',seq:20}).job);
    assert.equal(add(s,{...failure,event_id:'cancel',decision_reason:'SUPERSEDED'}).reason,'SUPERSEDED');
});

test('未確認不報已亮，逾時須處理，失時不造時間',()=>{
    const s=empty();
    assert(!add(s,{...base,phase:'REQUESTED',revision:1,lamp_feedback:'OFF'}).job);
    assert(!add(s,{...base,lamp_feedback:'UNKNOWN'}).job);
    const {job}=add(s,{...base,phase:'FAILED',lamp_feedback:'OFF',severity:'WARNING'});
    assert.equal(job.level,'CRITICAL');
    assert.match(text(job),/開燈未獲確認/);
    assert(!add(s,{...base,revision:3}).job);
    const badClock=add(s,{...fault,event_id:'clock',event_type:'TIME_FAULT',time_valid:false,
        timestamp:null,started_at:null,control_strategy:'BLOCKED',lamp_command:'OFF',phase:'FAILED'});
    assert.match(text(badClock.job),/時間無效/);
});

test('故障、候選預估、持續去重、仍未解除及復發',()=>{
    const s=empty();
    const {job}=add(s,{...fault,candidate_s1:{available:true,decision:'ON',at:base.timestamp,reason:'S1_READY'},
        candidate_s2:{available:false,decision:'S0',at:null,reason:'B_UNUSABLE'}});
    assert.match(text(job),/候選預估.*S1_READY.*B_UNUSABLE/);
    assert(!add(s).job);
    assert(!add(s,{...fault,revision:2}).job);
    add(s,{...fault,event_id:'net',event_type:'OFFLINE'});
    const done=add(s,{...recovery,revision:3}).job;
    assert.match(text(done),/持續 60 秒/);
    assert.match(text(done),/其餘未解除項目 裝置連線中斷/);
    assert(!add(s,{...recovery,revision:4}).job);
    assert(!add(s,{...fault,revision:5}).job);
    assert(add(s,{...fault,event_id:'again'}).job);
});

test('重啟載入已保存的 UUID 及內文，逾時與 5xx 有限退避',()=>{
    const state=empty(), receiver=mockLine([503,'LOST_RESPONSE']);
    const {job}=add(state);
    let disk;
    attempt(job,0,receiver,()=>{disk=JSON.stringify(state)},delays);
    assert.equal(receiver.calls.length,1);
    const restored=JSON.parse(disk);
    assert(!add(restored).job);
    const retry=restored.jobs[job.key];
    for(const t of [999,1000,2999,3000,9000]) attempt(retry,t,receiver,()=>{},delays);
    assert.deepEqual(retry.attempts.map(x=>x.at),[0,1000,3000]);
    assert.equal(retry.outcome,'API_ACCEPTED');
    assert.equal(retry.attempts[2].result,409);
    assert.equal(receiver.accepted.size,1);
    for(const call of receiver.calls) {
        assert.deepEqual(call,receiver.calls[0]);
        assert.equal(call.headers['X-Line-Retry-Key'],job.retry_key);
        assert(!('Authorization' in call.headers));
    }
});

test('一般 4xx 不重試、次數與 24 小時上限、結果未知',()=>{
    for(const code of [400,401,403,429,500,'TIMEOUT']) {
        const {job}=add(empty());
        const receiver=mockLine(Array(4).fill(code));
        for(const t of [0,1000,3000,20000]) attempt(job,t,receiver,()=>{},delays);
        assert.equal(receiver.calls.length,Number(code)<500 ? 1 : 3);
        assert.equal(job.outcome,code==='TIMEOUT'?'UNKNOWN':'FAILED');
    }
    const {job}=add(empty()), receiver=mockLine(['TIMEOUT']);
    attempt(job,0,receiver,()=>{},delays);
    attempt(job,86400000,receiver,()=>{},delays);
    assert.equal(receiver.calls.length,1);
    assert.equal(job.outcome,'UNKNOWN');
});

test('寫入失敗不推播，拒絕外部收件人，已恢復不再重送舊警告',()=>{
    const s=empty(), receiver=mockLine([503]);
    const {job}=add(s);
    assert.throws(()=>attempt(job,0,receiver,()=>{throw Error('disk')},delays),/disk/);
    assert.equal(receiver.calls.length,0);
    assert.throws(()=>requestFor({...job,recipient_alias:'external'}));
    assert.throws(()=>requestFor({...job,body:job.body.replace('"mock"','"external"')}));
    add(s,recovery);
    attempt(job,2000,receiver,()=>{},delays);
    assert.equal(job.outcome,'SUPERSEDED');
    assert.equal(receiver.calls.length,0);
});
