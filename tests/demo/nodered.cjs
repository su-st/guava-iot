'use strict';
// 載入真正的 Node-RED。第一輪保留 HTTP 節點但不給憑證，第二輪以假節點取代 HTTP。不 listen、不連外。
const fs=require('node:fs'), path=require('node:path'), assert=require('node:assert/strict');
const RED=require('../../.venv/nr/node_modules/node-red');
const {build}=require('../../node-red/notify/line_test.cjs');
const base=require('../../contracts/v1/examples/measured/event.json');
const boot='dev-'+'ab'.repeat(16), fake=process.argv[2]==='fake';
delete process.env.GUAVA_LINE_TEST_TOKEN; delete process.env.GUAVA_LINE_TEST_TO;
if (fake) { process.env.GUAVA_LINE_TEST_TOKEN='T'.repeat(60); process.env.GUAVA_LINE_TEST_TO='U'+'0'.repeat(32); }
const nodes=build([],boot);
if (fake) {
    const http=nodes.find(n=>n.type==='http request');
    Object.assign(http,{type:'function',outputs:1,libs:[],initialize:'',finalize:'',
        func:"if(!msg.headers.Authorization || JSON.parse(msg.payload).to[0]!=='U') return null;\nreturn {guavaJob:msg.guavaJob,statusCode:200,payload:'{}'};"});
}
const flows=[...nodes,{id:'t1',type:'tab',label:'t'},
    {id:'in1',type:'function',z:'t1',name:'',func:'return msg;',outputs:1,libs:[],initialize:'',finalize:'',x:1,y:1,wires:[['s1']]},
    {id:'s1',type:'subflow:a124000000000003',z:'t1',x:2,y:1,wires:[['d1']]},
    {id:'d1',type:'debug',z:'t1',active:false,tosidebar:false,console:false,complete:'payload',x:3,y:1,wires:[]}];
const dir=fs.mkdtempSync(path.resolve('.venv/line-test-'));
fs.writeFileSync(path.join(dir,'flows.json'),JSON.stringify(flows));
const wait=ms=>new Promise(r=>setTimeout(r,ms));
const guard=setTimeout(()=>process.exit(2),20000);
(async()=>{
    RED.init(require('node:http').createServer(),{userDir:dir,flowFile:'flows.json',httpAdminRoot:false,httpNodeRoot:false,
        logging:{console:{level:'error'}},externalModules:{autoInstall:false},functionExternalModules:false});
    await RED.start();
    for (let i=0;i<80 && !RED.nodes.getNode('d1');i++) await wait(100);
    const log=[];
    RED.nodes.getNode('d1').on('input',m=>log.push(m.payload));
    for (let i=0;i<2;i++) RED.nodes.getNode('in1').receive({topic:'guava/esp01/event',payload:{...base,boot_id:boot},retain:false});
    await wait(500);
    assert.equal(log.length,1);
    assert.equal(log[0].outcome,fake?'API_ACCEPTED':'NOT_CONFIGURED');
    assert(!JSON.stringify(log).includes('TTTTTT'));
    await RED.stop();
    fs.rmSync(dir,{recursive:true,force:true});
    clearTimeout(guard);
    console.log('Node-RED LINE test channel',fake?'fake HTTP':'no credentials','OK');
    process.exit(0);
})().catch(e=>{console.error(e);process.exit(1);});
