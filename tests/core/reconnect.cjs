'use strict';
// 記憶體 Broker 依次拒絕訂閱、允許訂閱、切斷連線，再驗證新會話。
const assert=require('node:assert/strict');
const {Duplex}=require('node:stream');
const mqtt=require('../../.venv/nr/node_modules/mqtt-packet');
const {reconnectSimulation}=require('../../firmware/guava_controller/src/mqtt/transport.cjs');
const will={topic:'guava/sim/esp01/status',payload:JSON.stringify({
    ...require('../../contracts/v1/examples/valid/status.json'),online:false,time_valid:false,
    timestamp:null,time_source:'UNKNOWN',error:'LOST'
}),retain:true,qos:1};
let connections=0, socket;
function create() {
    const parser=mqtt.parser({protocolVersion:4});
    const stream=new Duplex({read(){},write(buf,enc,done){parser.parse(buf);done();}});
    parser.on('packet',p=>{
        if (p.cmd==='connect') {
            connections++;
            assert.ok(p.clean && p.will.retain && p.will.qos===1);
            assert.equal(p.will.payload.toString(),will.payload);
            stream.push(mqtt.generate({cmd:'connack',returnCode:0,sessionPresent:false}));
        }
        if (p.cmd==='subscribe') stream.push(mqtt.generate({cmd:'suback',
            messageId:p.messageId,granted:connections<3?[1,128]:[1,1]}));
    });
    socket=stream;
    return stream;
}
const errors=[], changes=[], waits=[];
const timer=setTimeout(()=>process.exit(2),5000);
const link=reconnectSimulation(create,will,()=>assert.fail(),e=>errors.push(e.message),online=>{
    changes.push(online);
    if (online && connections===3) socket.destroy();
    if (online && connections===4) {
        link.close();
        assert.deepEqual(changes.slice(0,3),[true,false,true]);
        assert.equal(errors.length,2);
        assert.deepEqual(waits,[1000,2000,1000]);
        clearTimeout(timer);
    }
},{later:(fn,ms)=>{waits.push(ms);return setTimeout(fn,1);},random:()=>0});
