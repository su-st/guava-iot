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
    let subscribed=false;
    const closed=new Promise(resolve=>client.once('close',()=>{
        subscribed=false;
        resolve();
    }));
    const inbound = [prefix+'command', prefix+'schedule'];
    client.on('message', (topic, payload, packet) => {
        if (!subscribed || !inbound.includes(topic)) return onError(Error('route'));
        receive({topic, raw: payload.toString('base64'), qos: packet.qos, retain: packet.retain});
    });
    const ready = new Promise((resolve, reject) => {
        client.once('connect', () => client.subscribe(inbound, {qos: 1}, (error, grants) => {
            if (error || !grants || grants.length !== 2 || grants.some(g=>g.qos!==1))
                reject(error || Error('suback'));
            else {
                subscribed=true;
                resolve();
            }
        }));
        client.once('close', () => reject(Error('closed')));
    });
    function send({topic,raw,qos,retain}) {
        const type = topic.slice(prefix.length);
        const limit = new Map([['event',4096],['ack',1024],['status',1024],['telemetry',2048]]);
        const data = Buffer.from(raw,'base64');
        if (!subscribed || !client.connected || !topic.startsWith(prefix) || !limit.has(type) ||
            data.length>limit.get(type) || qos!==Number(type!=='telemetry') ||
            retain!==(type==='status')) throw Error('publish');
        return new Promise((resolve,reject) => client.publish(topic,data,{qos,retain},
            error => error ? reject(error) : resolve()));
    }
    return {ready, closed, send, close: () => client.end(true)};
}
// 只用注入的模擬串流。訂閱成功才交付連線，舊會話的回呼不得重啟或送入新會話。
function reconnectSimulation(create,will,receive,onError,change,
                             {later=setTimeout,random=Math.random}={}) {
    let current, timer, stopped=false, online=false, delay=1000;
    function retry() {
        if (stopped) return;
        timer=later(start,delay+Math.floor(random()*delay/4));
        delay=Math.min(delay*2,30000);
    }
    function start() {
        if (stopped) return;
        let link;
        try {
            link=connectSimulation(create(),will,
                p=>{if (link===current && !stopped) receive(p);},onError);
        } catch (error) {
            onError(error);
            retry();
            return;
        }
        current=link;
        const timeout=setTimeout(()=>link.close(),15000);
        link.ready.then(()=>{
            clearTimeout(timeout);
            if (current!==link || stopped) return;
            delay=1000;
            online=true;
            change(true);
        },error=>{
            clearTimeout(timeout);
            if (current!==link || stopped) return;
            onError(error);
            link.close();
        });
        link.closed.then(()=>{
            if (current!==link || stopped) return;
            current=null;
            if (online) {
                online=false;
                change(false);
            }
            retry();
        });
    }
    start();
    return {
        async send(packet) {
            if (!online || stopped) throw Error('offline');
            return current.send(packet);
        },
        close() {
            stopped=true;
            clearTimeout(timer);
            current?.close();
        }
    };
}
module.exports = {connectSimulation,reconnectSimulation};
