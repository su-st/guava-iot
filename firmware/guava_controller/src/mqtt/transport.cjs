// 僅注入模擬串流。每次連線建立新 client，不跨會話保留半包或離線命令。
const { MqttClient } = require('../../../../.venv/nr/node_modules/mqtt');

function connectSimulation(stream, will, receive, onError) {
    const prefix = will.topic.slice(0, -'status'.length);
    if (!/^guava\/sim\/[a-zA-Z0-9_-]+\/$/.test(prefix) ||
        will.topic !== prefix+'status' || will.qos !== 1 || !will.retain ||
        Buffer.byteLength(will.payload)>1024) throw Error('isolation');
    const client = new MqttClient(() => stream, {
        clientId: 'sim-'+prefix.split('/')[2], protocolVersion: 4, clean: true,
        reconnectPeriod: 0, queueQoSZero: false, will
    });
    client.on('error', onError);
    const inbound = [prefix+'command', prefix+'schedule'];
    client.on('message', (topic, payload, packet) => {
        if (!inbound.includes(topic)) return onError(Error('route'));
        receive({topic, raw: payload.toString('base64'), qos: packet.qos, retain: packet.retain});
    });
    const ready = new Promise((resolve, reject) => {
        client.once('connect', () => client.subscribe(inbound, {qos: 1}, (error, grants) => {
            if (error || grants.length !== 2 || grants.some(g=>g.qos!==1))
                reject(error || Error('suback'));
            else resolve();
        }));
        client.once('close', () => reject(Error('closed')));
    });
    function send({topic,raw,qos,retain}) {
        const type = topic.slice(prefix.length);
        const limit = new Map([['event',4096],['ack',1024],['status',1024],['telemetry',2048]]);
        const data = Buffer.from(raw,'base64');
        if (!client.connected || !topic.startsWith(prefix) || !limit.has(type) ||
            data.length>limit.get(type) || qos!==Number(type!=='telemetry') ||
            retain!==(type==='status')) throw Error('publish');
        return new Promise((resolve,reject) => client.publish(topic,data,{qos,retain},
            error => error ? reject(error) : resolve()));
    }
    return {ready, send, close: () => client.end(true)};
}
module.exports = {connectSimulation};
