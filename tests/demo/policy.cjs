'use strict';
const {randomUUID}=require('node:crypto');
const {register}=require('../../node-red/notify/policy.cjs');
const all=JSON.parse(require('node:fs').readFileSync(0,'utf8')), out={};
for (const [name,events] of Object.entries(all)) {
    const cfg={data_source:'measured',channel:'line-test',site_id:'sim-site',device_id:'esp01',device_boot:'dev-'+name};
    const state={incidents:{},jobs:{}};
    out[name]=events.map(m=>register(state,'guava/esp01/event',m,cfg,randomUUID,0,false).job)
        .filter(Boolean).map(j=>({text:JSON.parse(j.body).messages[0].text,detail:j.detail}));
}
process.stdout.write(JSON.stringify(out));
