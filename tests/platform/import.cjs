// 嵌入 Node-RED，不呼叫 listen，不對外提供服務。
const fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const RED=require("../../.venv/nr/node_modules/node-red");
const flows=require("../../node-red/flows.json");
const platform=require("../../node-red/platform.json");
const notify=require("../../node-red/notify/subflow.json");
assert.deepEqual(flows,[...notify,...platform]);
assert.equal(new Set(flows.map(n=>n.id)).size,flows.length);
const dir=fs.mkdtempSync(path.resolve(".venv/nr-check-"));
// 測試副本：Broker 不自動連線（維持離線），入庫寫到暫存資料庫
// Dashboard 需要 HTTP 伺服器，離線測試不載入 ui-* 節點（改以 start.ps1 實際啟動驗證）
const testFlows=flows.filter(n=>!n.type.startsWith("ui-")).map(n=>n.type==="mqtt-broker"?{...n,autoConnect:false}
 :n.type==="daemon"?{...n,args:n.args+" --db "+path.join(dir,"ingest.sqlite").replace(/\\/g,"/")}:n);
fs.writeFileSync(path.join(dir,"flows.json"),JSON.stringify(testFlows));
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
 // C 入庫路徑：封裝 → daemon(ingest.py) → 分流，正常進「入庫成功」、反例進「拒收」
 const byName=name=>RED.nodes.getNode(platform.find(n=>n.name===name).id);
 const okLog=[],rejLog=[];
 byName("入庫成功").on("input",m=>okLog.push(m.payload));
 byName("拒收").on("input",m=>rejLog.push(m.payload));
 const wrap=byName("封裝入庫行");
 for(let i=0;i<50 && !byName("ingest.py").running;i++) await wait(100);
 const raw=k=>Buffer.from(JSON.stringify(require(`../../contracts/v1/examples/valid/${k}.json`)));
 wrap.receive({topic:"guava/sim/esp01/telemetry",payload:raw("telemetry"),retain:false});
 wrap.receive({topic:"guava/sim/esp01/telemetry",payload:raw("telemetry"),retain:false});
 wrap.receive({topic:"guava/esp01/telemetry",payload:raw("telemetry"),retain:false});
 for(let i=0;i<100 && okLog.length+rejLog.length<3;i++) await wait(100);
 assert.deepEqual(okLog.map(r=>r.stored),[true,false]);
 assert.equal(rejLog.length,1);
 assert.equal(rejLog[0].reason,"route");
 console.log("Node-RED MQTT ingest, redelivery and reject OK");
 // 入庫成功的 event 交 D 通知子流程：第一次入庫才通知，QoS 1 重送不重複通知
 const nLog=[];
 byName("通知結果").on("input",m=>nLog.push(m.payload));
 wrap.receive({topic:"guava/sim/esp01/event",payload:raw("event"),retain:false});
 wrap.receive({topic:"guava/sim/esp01/event",payload:raw("event"),retain:false});
 for(let i=0;i<100 && okLog.length<4;i++) await wait(100);
 await wait(200);
 assert.deepEqual(okLog.slice(2).map(r=>[r.kind,r.stored]),[["event",true],["event",false]]);
 assert.equal(nLog.length,1);
 assert.equal(nLog[0].status,"MOCK_ONLY");
 assert.equal(JSON.parse(nLog[0].key)[1],require("../../contracts/v1/examples/valid/event.json").event_id);
 console.log("Node-RED stored event to D notify subflow, no repeat on redelivery OK");
 await RED.stop();
 clearTimeout(timer);
})().catch(e=>{console.error(e);process.exit(1)});
