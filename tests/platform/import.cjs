// 嵌入 Node-RED，不呼叫 listen，不對外提供服務。
const fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const RED=require("../../.venv/nr/node_modules/node-red");
const flows=require("../../node-red/flows.json");
const platform=require("../../node-red/platform.json");
const notify=require("../../node-red/notify/subflow.json");
assert.deepEqual(flows,[...notify,...platform]);
assert.equal(new Set(flows.map(n=>n.id)).size,flows.length);
const dir=fs.mkdtempSync(path.resolve(".venv/nr-check-"));
fs.writeFileSync(path.join(dir,"flows.json"),JSON.stringify(flows));
const wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const timer=setTimeout(()=>process.exit(2),15000);
(async()=>{
 RED.init(require("node:http").createServer(),{userDir:dir,flowFile:"flows.json",
   httpAdminRoot:false,httpNodeRoot:false,logging:{console:{level:"warn"}},
   externalModules:{autoInstall:false},functionExternalModules:false});
 await RED.start();
 const get=type=>RED.nodes.getNode(platform.find(n=>n.type===type).id);
 for(let i=0;i<60 && !get("debug");i++) await wait(100);
 const sink=get("debug"),src=get("inject");
 assert.ok(src && sink && get("function"));
 const log=[];
 sink.on("input",m=>log.push(m.payload));
 const event=require("../../contracts/v1/examples/valid/event.json");
 const topic="guava/sim/esp01/event";
 assert.deepEqual(JSON.parse(platform[1].payload),event);
 src.receive({});
 await wait(200);
 assert.equal(log.length,1);
 assert.equal(log[0].status,"MOCK_ONLY");
 const send=payload=>get("function").receive({topic,payload});
 send(event);
 for (const data_source of ["measured","replay"])
   send({...event,event_id:"forbidden-"+data_source,data_source});
 await wait(150);
 assert.equal(log.length,1);
 const fault={...event,event_id:"fault",phase:"DEGRADED",revision:1,severity:"WARNING",event_type:"AMBIENT_FAULT"};
 send(fault); send(fault);
 send({...fault,phase:"RECOVERED",revision:2,recovered_at:event.timestamp,severity:"RECOVERY"});
 await wait(200);
 assert.equal(log.length,3);
 console.log("Node-RED import, inject, mock, isolation, dedup and recovery OK");
 await RED.stop();
 clearTimeout(timer);
})().catch(e=>{console.error(e);process.exit(1)});
