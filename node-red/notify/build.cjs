'use strict';
const {register,bindBoot,belongsToBoot} = require('./policy.cjs');
const {requestFor,mockLine,attempt} = require('./line.cjs');
const cfg = require('../../config/simulation.json');
const delays = [1000,2000]; // 只供模擬
function readLedger(context) {
    return JSON.parse(JSON.stringify(context.get('ledger') || {incidents:{},jobs:{}}));
}
function execute(msg,context,node,RED,cfg,delays,responses) {
    const uuid = () => {
        const hex=(RED.util.generateId()+RED.util.generateId()).toLowerCase();
        return [hex.slice(0,8),hex.slice(8,12),'4'+hex.slice(13,16),
            (8+(parseInt(hex[16],16)%4)).toString(16)+hex.slice(17,20),hex.slice(20)].join('-');
    };
    const state=readLedger(context);
    const {job}=register(state,msg.topic,msg.payload,cfg,uuid,Date.now(),msg.retain);
    context.set('ledger',state);
    if (job) dispatch(job.key,context,node,delays,responses,cfg.device_boot);
}
function resume(context,node,delays,responses,boot) {
    const state=readLedger(context);
    bindBoot(state,boot);
    context.set('ledger',state);
    for (const job of Object.values(state.jobs)) {
        if (job.outcome==='PENDING') dispatch(job.key,context,node,delays,responses,boot);
    }
}
function dispatch(key,context,node,delays,responses,boot) {
    const receiver=mockLine(responses);
    function run() {
        const latest=readLedger(context);
        const item=latest.jobs[key];
        if (!item || item.outcome!=='PENDING' || !belongsToBoot(latest,item,boot)) return;
        attempt(item,Date.now(),receiver,()=>context.set('ledger',latest),delays);
        if (item.outcome==='PENDING') {
            setTimeout(run, Math.max(1,item.next-Date.now()));
            return;
        }
        // 回傳結果，不轉送上游 HTTP 設定或原始輸入。
        node.send({payload:{...item,text:JSON.parse(item.body).messages[0].text}});
    }
    run();
}

// 沿用既有 ID。C 合併前不改動與 flows.json 相符的第二階段快照。
// 由可信模擬主機交付當次開機識別。預設值僅供靜態契約範例。
function build(responses=[],deviceBoot=cfg.device_boot) {
    if (typeof deviceBoot!=='string' || !deviceBoot) throw Error('INVALID_BOOT');
    const nodes=structuredClone(require('./subflow.json'));
    nodes[0].name='D 智慧通知（僅模擬）';
    nodes[0].info='只接已驗證的 simulation 事件與即時狀態，使用假接收器，無 HTTP 連線。';
    nodes[1].name='分級、去重、追蹤恢復及 LINE 模擬';
    const shared=[belongsToBoot,bindBoot,requestFor,mockLine,attempt,readLedger,dispatch];
    const functions=[...shared,register,execute].map(f=>f.toString());
    const args = [{...cfg,device_boot:deviceBoot},delays,responses].map(x=>JSON.stringify(x)).join(',');
    nodes[1].func=functions.join('\n')+'\nexecute(msg,context,node,RED,'+args+');\nreturn null;';
    const initArgs=[delays,responses,deviceBoot].map(x=>JSON.stringify(x)).join(',');
    nodes[1].initialize=[...shared,resume]
        .map(f=>f.toString()).join('\n')+'\nresume(context,node,'+initArgs+');';
    return nodes;
}
if (require.main === module) {
    const path=require('node:path').resolve(__dirname,'../../.venv/d-notify.json');
    require('node:fs').writeFileSync(path,JSON.stringify(build(),null,2)+'\n');
    console.log(path);
}
module.exports={build,delays};
