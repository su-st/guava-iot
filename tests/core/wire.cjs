// 以記憶體 Duplex 模擬 Broker。雙向使用真正 MQTT 3.1.1 位元組及 PUBACK。
const {Duplex} = require('node:stream');
const assert = require('node:assert/strict');
const mqtt = require('../../.venv/nr/node_modules/mqtt-packet');
const {connectSimulation} = require('../../firmware/guava_controller/src/mqtt/transport.cjs');
const lines = require('node:readline').createInterface({input:process.stdin});
const parser = mqtt.parser({protocolVersion:4});
const received = [], published = [], acks = [];
const socket = new Duplex({
    read(){},
    write(chunk, enc, done) { parser.parse(chunk); done(); }
});
function inject(packet) {
    const buf = mqtt.generate(packet);
    // 刻意拆開固定標頭、剩餘長度及 JSON。
    for (let p=0; p<buf.length; p+=7) socket.push(buf.subarray(p,p+7));
}
parser.on('packet', p=>{
    switch (p.cmd) {
    case 'connect':
        assert.equal(p.protocolVersion,4);
        assert(p.clean && p.will.retain && p.will.qos===1);
        assert.equal(JSON.parse(p.will.payload).online,false);
        inject({cmd:'connack',returnCode:0,sessionPresent:false});
        break;
    case 'subscribe':
        assert.deepEqual(p.subscriptions.map(s=>[s.topic,s.qos]),
            ['command','schedule'].map(k=>['guava/sim/esp01/'+k,1]));
        inject({cmd:'suback',messageId:p.messageId,granted:[1,1]});
        break;
    case 'publish':
        published.push({topic:p.topic,raw:p.payload.toString('base64'),qos:p.qos,retain:p.retain});
        if (p.qos) inject({cmd:'puback',messageId:p.messageId});
        break;
    case 'puback': acks.push(p.messageId); break;
    default: throw Error(p.cmd);
    }
});
async function run() {
    let client, id=0;
    for await (const line of lines) {
        const input=JSON.parse(line);
        if (!client) {
            client = connectSimulation(socket,input.will,p=>received.push(p),e=>{throw e;});
            await client.ready;
        }
        const ids=[];
        for (const p of input.inbound) {
            if (p.qos===1) ids.push(id+1);
            inject({...p,cmd:'publish',payload:Buffer.from(p.raw,'base64'),messageId:++id});
        }
        for (const packet of input.outbound) await client.send(packet);
        await new Promise(resolve=>setImmediate(resolve));
        assert.equal(received.length,input.inbound.length);
        assert.deepEqual(acks.splice(0),ids);
        assert.deepEqual(published.splice(0),input.outbound);
        console.log(JSON.stringify(received.splice(0)));
    }
    client?.close();
}
run().catch(e=>{console.error(e);process.exit(1);});
