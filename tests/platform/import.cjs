// 嵌入 Node-RED，不呼叫 listen，不對外提供服務。
const fs=require("node:fs"), path=require("node:path"), assert=require("node:assert/strict");
const RED=require("../../.venv/nr/node_modules/node-red");
// GUAVA_FLOWS 指向以 merge.py --d-build 產生的新版組合檔時，改驗 D 新版子流程（不比對 subflow.json 快照）
const fresh=!!process.env.GUAVA_FLOWS;
const flows=require(fresh?path.resolve(process.env.GUAVA_FLOWS):"../../node-red/flows.json");
const platform=require("../../node-red/platform.json");
const notify=fresh?flows.slice(0,flows.length-platform.length):require("../../node-red/notify/subflow.json");
assert.deepEqual(flows,[...notify,...platform]);
assert.deepEqual(notify.slice(0,2).map(n=>n.id),["a124000000000003","a124000000000004"]);
assert.equal(new Set(flows.map(n=>n.id)).size,flows.length);
// 每條連線都要接到存在的節點；建立命令必須接到 MQTT 輸出（c644b40 曾因 ID 重用而遺失）
const byId=new Map(flows.map(n=>[n.id,n]));
for(const n of flows) for(const port of n.wires||[]) for(const id of port) assert.ok(byId.has(id),`${n.name||n.id} 連到不存在的 ${id}`);
const mk=flows.find(n=>n.name==="建立命令");
assert.equal(byId.get(mk.wires[0][0]).type,"mqtt out");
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
 if(!fresh){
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
 }
 // C 入庫路徑：封裝 → daemon(ingest.py) → 分流，正常進「入庫成功」、反例進「拒收」
 const byName=name=>RED.nodes.getNode(platform.find(n=>n.name===name).id);
 const okLog=[],rejLog=[];
 byName("入庫成功").on("input",m=>{ if(m.payload.kind) okLog.push(m.payload); });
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
 const ev=require("../../contracts/v1/examples/valid/event.json");
 assert.equal(fresh?nLog[0].event_id:JSON.parse(nLog[0].key)[1],ev.event_id);
 if(fresh) assert.ok(nLog[0].retry_key && nLog[0].outcome);
 console.log("Node-RED stored event to D notify subflow, no repeat on redelivery OK");
 // D_to_C_1222：先送保留再送即時，保留包不得攔截即時包；未知旗標的事件拒收
 const other={...ev,event_id:"esp01-sim-01-9",seq:ev.seq+40};
 const buf=Buffer.from(JSON.stringify(other));
 wrap.receive({topic:"guava/sim/esp01/event",payload:buf,retain:true});
 wrap.receive({topic:"guava/sim/esp01/event",payload:buf});
 wrap.receive({topic:"guava/sim/esp01/event",payload:buf,retain:false});
 for(let i=0;i<100 && okLog.length<5;i++) await wait(100);
 await wait(300);
 assert.deepEqual(rejLog.slice(1).map(r=>[r.reason,r.retained]),[["retained",true],["retained",null]]);
 assert.deepEqual(okLog.slice(4).map(r=>[r.event_id,r.stored,r.retained]),[[other.event_id,true,false]]);
 assert.equal(nLog.length,2);
 // 通知結果寫回 ingest.py 的 notifications 表（以 retry_key 更新）
 await wait(500);
 const rows=require("node:child_process").execFileSync(".venv/Scripts/python.exe",["-c",
   "import sqlite3,sys,json;c=sqlite3.connect(sys.argv[1]);print(json.dumps(c.execute('SELECT event_id,status,retry_key FROM notifications ORDER BY event_id').fetchall()))",
   path.join(dir,"ingest.sqlite")],{encoding:"utf8"});
 assert.deepEqual(JSON.parse(rows).map(r=>r[0]),[ev.event_id,other.event_id]);
 console.log("Node-RED retained/live isolation and notification ledger OK");
 await RED.stop();
 clearTimeout(timer);
})().catch(e=>{console.error(e);process.exit(1)});
