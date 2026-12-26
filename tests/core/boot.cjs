'use strict';
// 同一個通知帳本跨兩次已核定的模擬開機，輸入訊息不得自行切換身分。
const assert=require('node:assert/strict');
const {build}=require('../../node-red/notify/build.cjs');
const boots=JSON.parse(require('node:fs').readFileSync(0,'utf8'));
let ledger;
const context={get:()=>ledger,set:(_,v)=>{ledger=v;}};
const sent=[];
const node={send:m=>sent.push(m.payload)};
const RED={util:{generateId:()=>require('node:crypto').randomBytes(8).toString('hex')}};
for (const [boot,events] of boots) {
    const fn=new Function('msg','context','node','RED',build([],boot)[1].func);
    const seq=boot===boots[0][0]?100:1;
    const status={...require('../../contracts/v1/examples/valid/status.json'),boot_id:boot,seq};
    fn({topic:'guava/sim/esp01/status',payload:status,retain:false},context,node,RED);
    assert.equal(ledger.status.seq,seq);
    const deliver=payload=>fn({topic:'guava/sim/esp01/event',payload,retain:false},context,node,RED);
    for (const event of events) { deliver(event); deliver(event); }
    deliver({...boots[0][1][1],boot_id:boot===boots[0][0]?boots[1][0]:boots[0][0],event_id:'foreign'});
}
assert.deepEqual(sent.map(x=>x.command_id),['c7','c8']);
assert.equal(Object.keys(ledger.jobs).length,2);
assert.equal(Object.keys(ledger.incidents).length,2);
