'use strict';

// 僅產生 Messaging API 推播請求，無網路客戶端、帳號或授權標頭。
function requestFor(job) {
    const body = JSON.parse(job.body);
    if (job.status !== 'MOCK_ONLY' || job.recipient_alias !== 'mock' || body.to !== 'mock' ||
        body.messages.length !== 1 || body.messages[0].type !== 'text' ||
        typeof body.messages[0].text !== 'string' || !body.messages[0].text.length ||
        body.messages[0].text.length > 5000 ||
        !/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/i.test(job.retry_key))
        throw Error('INVALID_MOCK_REQUEST');
    return {method:'POST',url:'https://api.line.me/v2/bot/message/push',
        headers:{'Content-Type':'application/json','X-Line-Retry-Key':job.retry_key},body:job.body};
}

// 模擬接收器保存實際收件內容。測試可指定逾時、HTTP 結果或回應遺失。
function mockLine(responses=[]) {
    const accepted = new Map();
    const calls = [];
    function push(request) {
        const key = request.headers['X-Line-Retry-Key'];
        if (request.method !== 'POST' || request.url !== 'https://api.line.me/v2/bot/message/push' ||
            JSON.parse(request.body).to !== 'mock' || Object.keys(request.headers).length !== 2)
            throw Error('NOT_MOCK');
        calls.push(request);
        if (accepted.has(key)) {
            if (accepted.get(key) !== request.body) throw Error('RETRY_BODY_CHANGED');
            return 409;
        }
        const code = responses.length ? responses.shift() : 200;
        if (code === 200 || code === 'LOST_RESPONSE') accepted.set(key,request.body);
        return code === 'LOST_RESPONSE' ? 'TIMEOUT' : code;
    }
    return {accepted,calls,push};
}

// 每次呼叫最多嘗試一次。由呼叫端排程，禁止在控制迴圈等待。
function attempt(job, now, receiver, save, delays) {
    if (job.outcome !== 'PENDING' || now < (job.next ?? job.created)) return;
    const index = job.attempts.length;
    if (index > delays.length || now-job.created >= 86400000) {
        job.outcome='UNKNOWN';
        save();
        return;
    }
    const request = requestFor(job);
    const record = {at:now,result:'UNKNOWN'};
    job.attempts.push(record);
    job.next = now+(delays[index] ?? 0);
    save(); // 登記鍵、內文與本次嘗試成功後才交接
    const code = receiver.push(request);
    record.result=code;
    if (code === 200 || code === 409) job.outcome='API_ACCEPTED';
    else if (code === 'TIMEOUT' || (code >= 500 && code < 600)) {
        if (index === delays.length)
            job.outcome=job.attempts.some(a=>a.result==='TIMEOUT') ? 'UNKNOWN' : 'FAILED';
    } else job.outcome='FAILED';
    save();
}
module.exports = {requestFor,mockLine,attempt};
