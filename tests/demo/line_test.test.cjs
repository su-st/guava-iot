'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const {randomUUID}=require('node:crypto');
const {build,delays,cap}=require('../../node-red/notify/line_test.cjs');
const mock=require('../../node-red/notify/build.cjs');
const base=require('../../contracts/v1/examples/measured/event.json');
const boot='dev-'+'ab'.repeat(16);
const event={...base,boot_id:boot};
const topic='guava/esp01/event';
const secret='T'.repeat(60), to='U'+'0'.repeat(32); // 合成值

function rig(env={GUAVA_LINE_TEST_TOKEN:secret,GUAVA_LINE_TEST_TO:to}) {
    let saved;
    const http=[], results=[], timers=[];
    const code=new Function('msg','context','node','RED','env','setTimeout',build([],boot)[1].func);
    const run=msg=>code(msg,{get:()=>structuredClone(saved),set:(_,v)=>{saved=structuredClone(v);}},
        {send:([r,h])=>{ if(r) results.push(r.payload); if(h) http.push(h); }},
        {util:{generateId:()=>randomUUID().replaceAll('-','').slice(0,16)}},{get:k=>env[k]},(f,ms)=>timers.push({f,ms}));
    // 旗標缺少與 false 不同，不能用預設參數補值。
    const send=(...a)=>run({topic:a[2] ?? topic,payload:a[0] ?? event,retain:a.length<2 ? false : a[1]});
    const reply=(statusCode,i=http.length-1)=>run({guavaJob:http[i].guavaJob,statusCode,payload:'x'});
    return {http,results,timers,send,reply,state:()=>saved};
}

test('成功推播一次，去重，憑證不進帳本與結果',()=>{
    const r=rig();
    r.send(); r.send();
    assert.equal(r.http.length,1);
    const h=r.http[0], body=JSON.parse(h.payload);
    assert.equal(h.url,'https://api.line.me/v2/bot/message/push');
    assert.equal(body.to,to);
    assert.match(h.headers['X-Line-Retry-Key'],/^[0-9a-f-]{36}$/);
    r.reply(200);
    assert.equal(r.results.length,1);
    assert.equal(r.results[0].outcome,'API_ACCEPTED');
    assert.equal(r.results[0].status,'LINE_TEST');
    assert.equal(r.results[0].recipient_alias,'line-test');
    for (const x of [r.state(),r.results,build([],boot)]) {
        assert(!JSON.stringify(x).includes(secret));
        assert(!JSON.stringify(x).includes(to));
    }
    r.reply(200); // 重複回應不得再次回報
    assert.equal(r.results.length,1);
});
test('逾時與 5xx 使用同一重試鍵，次數有上限',()=>{
    const r=rig();
    r.send(); r.reply('ETIMEDOUT');
    assert.equal(r.timers[0].ms,delays[0]);
    r.timers[0].f(); r.reply(500);
    r.timers[1].f(); r.reply(503);
    assert.equal(r.http.length,3);
    assert.equal(new Set(r.http.map(h=>h.headers['X-Line-Retry-Key'])).size,1);
    assert.equal(new Set(r.http.map(h=>h.payload)).size,1);
    assert.equal(r.results[0].outcome,'UNKNOWN');
    assert.equal(r.timers.length,2);
    const accepted=rig();
    accepted.send(); accepted.reply('ETIMEDOUT'); accepted.timers[0].f(); accepted.reply(409);
    assert.equal(accepted.results[0].outcome,'API_ACCEPTED');
    const denied=rig();
    denied.send(); denied.reply(401);
    assert.equal(denied.results[0].outcome,'FAILED');
    assert.equal(denied.timers.length,0);
});
test('缺少憑證或收件者不是單一使用者時不連線',()=>{
    for (const env of [{},{GUAVA_LINE_TEST_TOKEN:secret},{GUAVA_LINE_TEST_TOKEN:'short',GUAVA_LINE_TEST_TO:to},
        {GUAVA_LINE_TEST_TOKEN:secret,GUAVA_LINE_TEST_TO:'C'+'0'.repeat(32)},
        {GUAVA_LINE_TEST_TOKEN:secret,GUAVA_LINE_TEST_TO:to+','+to}]) {
        const r=rig(env);
        r.send();
        assert.equal(r.http.length,0);
        assert.equal(r.results[0].outcome,'NOT_CONFIGURED');
    }
});
test('模擬、重播、保留包、錯路由與舊開機全部拒絕',()=>{
    const r=rig();
    r.send({...event,data_source:'simulation'}); r.send({...event,data_source:'replay'});
    r.send(event,true); r.send(event,undefined);
    r.send(event,false,'guava/sim/esp01/event'); r.send({...event,boot_id:'dev-'+'cd'.repeat(16)});
    assert.equal(r.http.length+r.results.length,0);
});
test('推播數量有上限',()=>{
    const r=rig();
    for (let i=0;i<cap+3;i++) r.send({...event,event_id:'e'+i,seq:10+i});
    assert.equal(r.http.length,cap);
    assert.deepEqual(r.results.map(x=>x.outcome),['CAPPED','CAPPED','CAPPED']);
});
test('建置拒絕模擬 boot 與假回應，模擬子流程仍無 HTTP',()=>{
    for (const b of ['','sim-01','dev-1',undefined]) assert.throws(()=>build([],b));
    assert.throws(()=>build([200],boot));
    const nodes=build([],boot);
    assert.deepEqual(nodes.slice(0,2).map(n=>n.id),['a124000000000003','a124000000000004']);
    assert.equal(nodes.filter(n=>n.type==='http request').length,1);
    // C 平台流程已使用 a124…0005、0006，合併時不可重複。
    const used=new Set(require('../../node-red/platform.json').map(n=>n.id));
    assert(!nodes.some(n=>used.has(n.id)));
    assert(!mock.build().some(n=>n.type.includes('http')));
});
