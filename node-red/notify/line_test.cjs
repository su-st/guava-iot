'use strict';
// 展示用測試官方帳號。只在 Node-RED 程序環境讀取權杖與收件者，不寫入流程、帳本、訊息或記錄。
// 與 build.cjs 相同介面，C 可用 merge.py --d-build node-red/notify/line_test.cjs --boot <可信裝置 boot> 合併。
const {register,bindBoot,belongsToBoot}=require('./policy.cjs');
const sim=require('../../config/simulation.json');
const delays=[5000,20000];
const cap=40; // 每次開機帳本的推播上限，避免誤用測試額度
const HTTP='a1240000000000d5', FUNC='a124000000000004', SUBFLOW='a124000000000003';

function readLedger(context) {
    return JSON.parse(JSON.stringify(context.get('ledger') || {incidents:{},jobs:{},pushed:0}));
}
// 收件者只接受單一使用者 ID，群組與聊天室一律拒絕。
function credentials(env) {
    const token=env.get('GUAVA_LINE_TEST_TOKEN'), to=env.get('GUAVA_LINE_TEST_TO');
    return typeof token==='string' && /^[A-Za-z0-9+/=_.-]{40,}$/.test(token) &&
        typeof to==='string' && /^U[0-9a-f]{32}$/.test(to) ? {token,to} : null;
}
function report(node,job) {
    node.send([{payload:{...job,text:JSON.parse(job.body).messages[0].text}},null]);
}
function push(key,context,node,env,boot,cap) {
    const state=readLedger(context), job=state.jobs[key];
    if (!job || job.outcome!=='PENDING' || job.inflight || !belongsToBoot(state,job,boot)) return;
    const auth=credentials(env);
    if (!auth || state.pushed>=cap) {
        job.outcome=auth ? 'CAPPED' : 'NOT_CONFIGURED';
        context.set('ledger',state);
        report(node,job);
        return;
    }
    state.pushed++;
    job.inflight=true;
    job.attempts.push({at:Date.now(),result:'UNKNOWN'});
    context.set('ledger',state); // 先登記嘗試與重試鍵，再交給 HTTP
    node.send([null,{guavaJob:key,method:'POST',url:'https://api.line.me/v2/bot/message/push',
        headers:{'Content-Type':'application/json',Authorization:['Bearer',auth.token].join(' '),'X-Line-Retry-Key':job.retry_key},
        payload:JSON.stringify({to:auth.to,messages:JSON.parse(job.body).messages}),requestTimeout:10000}]);
}
function settle(msg,context,node,env,delays,boot,cap) {
    const state=readLedger(context), job=state.jobs[msg.guavaJob];
    if (!job || !job.inflight) return;
    const code=Number.isInteger(msg.statusCode) ? msg.statusCode : 'TIMEOUT';
    delete job.inflight;
    job.attempts.at(-1).result=code;
    if (job.outcome==='PENDING') {
        const retry=code==='TIMEOUT' || (code>=500 && code<600);
        if (code===200 || code===409) job.outcome='API_ACCEPTED';
        else if (!retry) job.outcome='FAILED';
        else if (job.attempts.length>delays.length) job.outcome=
            job.attempts.some(a=>a.result==='TIMEOUT') ? 'UNKNOWN' : 'FAILED';
    }
    context.set('ledger',state);
    if (job.outcome==='PENDING')
        setTimeout(()=>push(job.key,context,node,env,boot,cap),delays[job.attempts.length-1]);
    else report(node,job);
}
function execute(msg,context,node,RED,env,cfg,delays,cap) {
    if (msg.guavaJob!==undefined) { settle(msg,context,node,env,delays,cfg.device_boot,cap); return; }
    const uuid=()=>{
        const hex=(RED.util.generateId()+RED.util.generateId()).toLowerCase();
        return [hex.slice(0,8),hex.slice(8,12),'4'+hex.slice(13,16),
            (8+(parseInt(hex[16],16)%4)).toString(16)+hex.slice(17,20),hex.slice(20)].join('-');
    };
    const state=readLedger(context);
    const {job}=register(state,msg.topic,msg.payload,cfg,uuid,Date.now(),msg.retain);
    context.set('ledger',state);
    if (job) push(job.key,context,node,env,cfg.device_boot,cap);
}
function build(responses=[],deviceBoot='') {
    if (!Array.isArray(responses) || responses.length) throw Error('NO_MOCK_RESPONSES');
    // 只接受裝置本次開機識別，禁止沿用模擬值。
    if (!/^dev-[0-9a-f]{32}$/.test(deviceBoot)) throw Error('INVALID_BOOT');
    const cfg={data_source:'measured',channel:'line-test',site_id:sim.site_id,device_id:sim.device_id,device_boot:deviceBoot};
    const nodes=structuredClone(require('./subflow.json'));
    const [flow,func]=nodes;
    flow.name='D 智慧通知（測試官方帳號）';
    flow.info='只接已驗證的 measured 事件與即時狀態，推播給一位同意的組員。未設定環境變數時不連線。';
    func.name='分級、去重與測試推播';
    func.outputs=2;
    func.wires=[[],[HTTP]];
    func.func=[belongsToBoot,bindBoot,register,readLedger,credentials,report,push,settle,execute]
        .map(f=>f.toString()).join('\n')+'\nexecute(msg,context,node,RED,env,'+
        [cfg,delays,cap].map(x=>JSON.stringify(x)).join(',')+');\nreturn null;';
    func.initialize='';
    nodes.push({id:HTTP,type:'http request',z:SUBFLOW,name:'LINE 測試推播',method:'use',ret:'txt',paytoqs:'ignore',
        url:'',tls:'',persist:false,proxy:'',insecureHTTPParser:false,authType:'',senderr:false,headers:[],
        x:480,y:200,wires:[[FUNC]]});
    return nodes;
}
module.exports={build,delays,cap};
