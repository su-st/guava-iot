'use strict';
// 真正載入 D 的新版子流程，借用 C 的測試路由，不改動共同匯出檔。
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const RED=require('../../.venv/nr/node_modules/node-red');
const {build}=require('../../node-red/notify/build.cjs');
const platform=require('../../node-red/platform.json');
const events=JSON.parse(fs.readFileSync(0,'utf8'));
const dir=fs.mkdtempSync(path.resolve('.venv/d-notify-'));
const flows=[...build(['LOST_RESPONSE'],process.argv[2]),...platform];
assert.equal(new Set(flows.map(n=>n.id)).size,flows.length);
assert(!flows.some(n=>n.type.includes('http')));
// 與 import.cjs 相同：Dashboard 需要 HTTP 伺服器，離線測試不載入 ui-* 節點。
const testFlows=flows.filter(n=>!n.type.startsWith('ui-'));
fs.writeFileSync(path.join(dir,'flows.json'),JSON.stringify(testFlows));
const pause=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const timer=setTimeout(()=>process.exit(2),15000);
async function run(){
    RED.init(require('node:http').createServer(),{userDir:dir,flowFile:'flows.json',
        httpAdminRoot:false,httpNodeRoot:false,logging:{console:{level:'error'}},
        externalModules:{autoInstall:false},functionExternalModules:false});
    await RED.start();
    const get=type=>RED.nodes.getNode(platform.find(n=>n.type===type).id);
    for(let n=0;n<60 && !get('debug');n++) await pause(100);
    const log=[];
    get('debug').on('input',m=>log.push(m.payload));
    const send=(payload,retain=false)=>get('function').receive({topic:'guava/sim/esp01/event',payload,retain});
    send({...events[0],event_id:'blocked-retained'},true);
    for(const e of events) {
        send(e);
        send(e);
        // 讓第一次告警完成重試，再驗證後面的恢復。
        if(e.phase==='DEGRADED') await pause(1300);
    }
    for (const source of ['measured','replay'])
        send({...events[0],data_source:source,event_id:'blocked-'+source});
    await pause(1400);
    for(const item of log) {
        assert.equal(item.status,'MOCK_ONLY');
        assert.equal(item.outcome,'API_ACCEPTED');
        assert.deepEqual([...item.attempts].map(a=>a.result),['TIMEOUT',409]);
        assert.equal(JSON.parse(item.body).to,'mock');
    }
    await RED.stop();
    console.log(JSON.stringify(log));
    clearTimeout(timer);
}
run().catch(e=>{console.error(e);process.exit(1)});
