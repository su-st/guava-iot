'use strict';

// 舊帳本的工作未記 boot，須由原案件核對。找不到依據時不補送。
function belongsToBoot(state,job,boot) {
    return state.boot===boot && state.incidents[job.incident]?.boot===boot &&
        (job.boot===undefined || job.boot===boot);
}

function bindBoot(state,boot) {
    if (state.boot!==boot) {
        state.boot=boot;
        delete state.status;
        delete state.lastEventSeq;
        delete state.lampFailure;
        for (const item of Object.values(state.incidents)) {
            if (item.boot!==boot && !item.closed) item.unresolved=true;
        }
    }
    for (const job of Object.values(state.jobs)) {
        if (job.outcome==='PENDING' && !belongsToBoot(state,job,boot)) job.outcome='RECONCILE';
    }
}

// 只處理上游已依 MQTT v1.1 驗證的事件及即時狀態。此函式也會嵌入 Node-RED Function。
function register(state, topic, m, cfg, uuid, now, retained=true) {
    const skip = reason => ({reason});
    // 實測只有展示建置明示 channel=line-test 才放行。設定與封包來源、路由必須完全一致。
    const demo = cfg.data_source === 'measured' && cfg.channel === 'line-test';
    if (!m || !(demo || cfg.data_source === 'simulation') || m.data_source !== cfg.data_source ||
        topic !== (demo ? 'guava/' : 'guava/sim/')+cfg.device_id+'/'+m.kind ||
        m.schema_version !== '1.1' || m.device_id !== cfg.device_id ||
        m.site_id !== cfg.site_id || m.boot_id !== cfg.device_boot) return skip('ISOLATION');
    const cancel = incident => {
        for (const old of Object.values(state.jobs)) {
            if (old.incident === incident && old.outcome === 'PENDING') old.outcome='SUPERSEDED';
        }
    };
    if (m.kind === 'status') {
        // 只以同一開機的新鮮即時快照對帳。缺歷史時間的案件不補造恢復。
        if (retained !== false || m.online !== true || m.time_valid !== true ||
            !Number.isFinite(Date.parse(m.timestamp)) || !Number.isSafeInteger(m.seq) || m.seq<0 ||
            !Array.isArray(m.active_event_ids) ||
            !m.active_event_ids.every(id=>typeof id==='string' && id)) return skip('STALE');
        bindBoot(state,cfg.device_boot);
        if (m.seq <= (state.status?.seq ?? -1) || m.seq <= (state.lastEventSeq ?? -1)) return skip('STALE');
        state.status={seq:m.seq,active:m.active_event_ids};
        for (const [key,item] of Object.entries(state.incidents)) {
            if (item.closed || item.seq >= m.seq || (item.start !== null && m.error!=='RECONCILE') ||
                item.boot !== m.boot_id || state.status.active.includes(item.id)) continue;
            item.unresolved=true;
            // 缺席只表示待對帳。可信起點仍可接收較新的同案恢復。
            item.closed=item.start===null;
            cancel(key);
        }
        return skip('RECONCILE');
    }
    // 必須由接收端明示即時事件，保留包與旗標缺失均不得改動案件或待送工作。
    if (m.kind !== 'event' || retained !== false || m.notification_status !== 'UNSENT')
        return skip('ISOLATION');
    const fault = {
        AMBIENT_FAULT: ['環境光照感測異常','檢查環境光敏電阻與接線'],
        CWA_FAULT: ['官方日照資料不可用','核對官方資料與有效期限'],
        OFFLINE: ['裝置連線中斷','檢查供電及網路，離線期間無法即時推播'],
        TIME_FAULT: ['時間失效','檢查校時及裝置重啟紀錄'],
        SCHEDULE_FAULT: ['無可用日照排程','核對日期、日落與翌日日出'],
        LAMP_FAULT: ['燈具回饋異常','檢查燈具、供電及燈旁感測器']
    };
    const {phase, event_type:type, event_id:id, revision:rev} = m;
    const lamp = type === 'LAMP_ON' || type === 'LAMP_OFF';
    const recovered = phase === 'RECOVERED';
    const target = type === 'LAMP_ON' ? 'ON' : 'OFF';
    const validTime = t => typeof t === 'string' && t.endsWith('+08:00') && Number.isFinite(Date.parse(t));
    if (typeof id !== 'string' || !id || !Number.isSafeInteger(rev) || rev < 1 ||
        (!lamp && !Object.hasOwn(fault,type)) ||
        !(lamp ? ['REQUESTED','CONFIRMED','FAILED'] : ['DEGRADED','FAILED','RECOVERED']).includes(phase) ||
        !['AUTO','MANUAL'].includes(m.mode) ||
        !['NORMAL','HOLD','S0','BLOCKED','MANUAL'].includes(m.control_strategy) ||
        !['ON','OFF','PENDING','UNKNOWN'].includes(m.lamp_feedback) ||
        !['ON','OFF'].includes(m.lamp_command) ||
        (m.time_valid === true ? !validTime(m.timestamp) || !validTime(m.started_at) ||
            Date.parse(m.timestamp)<Date.parse(m.started_at) :
            m.time_valid !== false || m.timestamp !== null || m.control_strategy !== 'BLOCKED') ||
        (recovered ? m.severity !== 'RECOVERY' || !m.time_valid || !validTime(m.recovered_at) ||
            Date.parse(m.recovered_at)<Date.parse(m.started_at) ||
            Date.parse(m.recovered_at)>Date.parse(m.timestamp) : m.recovered_at !== null))
        return skip('INVALID');
    if (lamp && phase !== 'FAILED' && m.lamp_command !== target) return skip('UNCONFIRMED');
    if (phase === 'CONFIRMED' && m.lamp_feedback !== target)
        return skip('UNCONFIRMED');
    const incident = JSON.stringify([m.site_id,m.device_id,id]);
    const previous = state.incidents[incident];
    if (lamp && previous && Object.hasOwn(previous,'commandId') && previous.commandId !== m.command_id)
        return skip('COMMAND_CONFLICT');
    if (previous && (previous.closed || rev <= previous.rev || previous.type !== type ||
        (previous.unresolved && !recovered && state.status?.seq > m.seq) ||
        previous.start !== m.started_at || phase === 'REQUESTED' ||
        (previous.phase === 'FAILED' && phase === 'DEGRADED'))) return skip('STALE');
    // 已確認故障的策略切換不能因單筆可疑樣本而被吞掉。
    const observed = ['OBSERVED_AFTER_RESTART','OBSERVED_AFTER_SYNC'].includes(m.decision_reason);
    if (type === 'AMBIENT_FAULT' && m.ambient_health === 'SUSPECT' && !recovered && !previous && !observed)
        return skip('SUSPECT');
    bindBoot(state,cfg.device_boot);
    const mode = m.mode+'/'+m.control_strategy;
    state.lastEventSeq=Math.max(state.lastEventSeq ?? -1,m.seq);
    const closed = recovered || (lamp && phase !== 'REQUESTED');
    const switched = type==='AMBIENT_FAULT' && phase==='DEGRADED' && previous &&
        previous.strategy !== m.control_strategy;
    const unresolved = !closed && m.started_at===null && state.status?.seq>m.seq &&
        !state.status.active.includes(id);
    state.incidents[incident] = {type,rev,phase,closed:closed || unresolved,start:m.started_at,
        id,seq:m.seq,boot:m.boot_id,strategy:m.control_strategy,unresolved,commandId:m.command_id,
        at:m.timestamp,feedback:m.lamp_feedback,command:m.lamp_command,
        origin:previous?.origin ?? mode, reason:previous?.reason ?? m.decision_reason};
    if (unresolved) {
        cancel(incident);
        return skip('RECONCILE');
    }
    // 先收到解除快照時保留終態，較晚抵達的舊警報只供對帳。
    if (recovered && !previous) return skip('RECONCILE');
    if (phase === 'REQUESTED') return skip('WAIT_FEEDBACK');
    if (lamp && phase === 'FAILED' && m.decision_reason === 'SUPERSEDED') return skip('SUPERSEDED');

    const alias = demo ? 'line-test' : 'mock';
    // 僅通知表以修訂區分策略轉換。MQTT 仍使用原階段。
    const noticePhase = switched ? 'DEGRADED@'+rev : phase;
    const key = JSON.stringify([m.device_id,id,noticePhase,alias]);
    if (previous && phase===previous.phase && !switched) return skip('DUPLICATE');
    if (state.jobs[key]) return skip('DUPLICATE');
    // Monitor 同輪依序產生動作逾時和保護鎖事件。保留兩筆事件，只推一次。
    const last = state.lampFailure;
    if (phase === 'FAILED' && (lamp || type === 'LAMP_FAULT') && m.time_valid) {
        // 以原始序號辨認動作在前、鎖定在後，兩者可亂序到達。
        // 舊版中間可能夾一筆主光異常，需有同輪證據，不能只憑序號差合併。
        const actionSeq=lamp ? m.seq : last?.seq;
        const lockSeq=lamp ? last?.seq : m.seq;
        const paired=lockSeq===actionSeq+1 || (lockSeq===actionSeq+2 &&
            Object.values(state.incidents).some(x=>x.boot===m.boot_id &&
                x.seq===actionSeq+1 && x.type==='AMBIENT_FAULT' && x.phase==='DEGRADED' &&
                x.at===m.timestamp && x.feedback===m.lamp_feedback && x.command===m.lamp_command));
        if (last && last.lamp !== lamp && paired &&
            last.at === m.timestamp && last.reason === m.decision_reason &&
            last.feedback === m.lamp_feedback && last.command === m.lamp_command) {
            state.incidents[incident].mergedInto=last.key;
            state.lampFailure=null;
            return skip('MERGED');
        }
        state.lampFailure={lamp,key,seq:m.seq,at:m.timestamp,reason:m.decision_reason,
            feedback:m.lamp_feedback,command:m.lamp_command};
    }
    const level = recovered ? 'RECOVERY' : lamp && phase === 'CONFIRMED' ? 'INFO' :
        phase === 'FAILED' || ['LAMP_FAULT','TIME_FAULT','SCHEDULE_FAULT'].includes(type) ||
        m.severity === 'CRITICAL' || (type==='AMBIENT_FAULT' && m.control_strategy==='BLOCKED') ? 'CRITICAL' : 'WARNING';
    const label = {INFO:'資訊',WARNING:'警告',CRITICAL:'需處理',RECOVERY:'恢復'}[level];
    const action = type === 'LAMP_ON' ? '開燈' : '關燈';
    const title = lamp ? (phase === 'CONFIRMED' ? action+'已由光學回饋確認' : action+'未獲確認') :
        fault[type][0]+(recovered ? '已解除' : '');
    const advice = recovered ? '核對恢復後策略及剩餘異常' :
        lamp ? (phase === 'CONFIRMED' ? '保留量測紀錄' : fault.LAMP_FAULT[1]) : fault[type][1];
    // 觸發原因取同案第一筆，光學確認不覆蓋原因。
    const origin = previous?.reason ?? m.decision_reason;
    const trigger = {SUNSET_REACHED:'日落',CUTOFF_REACHED:'日落（夜間時段結束）',DARK_CONFIRMED:'光照',
        BRIGHT_CONFIRMED:'光照',CWA_S0:'備援',MANUAL:'手動',MANUAL_ENDED:'手動（返回自動）'}[origin] ??
        (type === 'AMBIENT_FAULT' ? '備援' : lamp ? '保護停機或其他' : null);
    const candidate = c => !c ? '未提供' : (c.available ? c.decision : '不可用／'+c.decision)+
        (c.at ? ' '+c.at : '')+'（'+c.reason+'）';
    const lines = [
        (demo ? '【實測展示・' : '【模擬・')+label+'】'+title,
        m.site_id+'／'+m.device_id+'　事件 '+id+' #'+rev,
        m.time_valid ? '事件時間 '+m.timestamp+'（已校時）' : '時間無效，待核對',
        '原因 '+(lamp && previous && !m.decision_reason.startsWith(previous.reason+'/') ? previous.reason+' → ' : '')+m.decision_reason+'，處置 '+m.action,
        ...(trigger ? ['觸發 '+trigger] : []),
        '實際模式 '+mode+'，依據 '+m.basis+'，正常來源 '+m.normal_source,
        '環境光 '+m.ambient_health+'，排程'+(m.schedule_valid?'有效':'無效'),
        '本事件命令 '+m.lamp_command+(phase === 'CONFIRMED' ? '，確認時回饋 ' : '，事件當時光學回饋 ')+m.lamp_feedback,
        '候選預估（未致動） S1 '+candidate(m.candidate_s1)+'、S2 '+candidate(m.candidate_s2),
        '限制 '+m.limitations
    ];
    if (observed) lines.push('重啟或校時後重新觀察，先前起點待對帳');
    if (switched) lines.push('策略切換 '+previous.strategy+' → '+m.control_strategy);
    if (m.control_strategy === 'S0') lines.push('採用氣象署 S0 時間備援，無法排除燈具故障');
    if (lamp && phase === 'FAILED' && m.control_strategy === 'BLOCKED')
        lines.push('已停止開燈，請先檢查燈具回饋與安全鎖');
    if (recovered) {
        const seconds = (Date.parse(m.recovered_at)-Date.parse(m.started_at))/1000;
        // 其他事件已可信不代表失時案件已解除。缺即時狀態時只列待對帳。
        const uncertain = x => x.unresolved || (!x.closed && x.start===null &&
            !(state.status?.seq>x.seq && state.status.active.includes(x.id)));
        const open = Object.values(state.incidents).filter(x => !x.closed && !uncertain(x) && x.phase !== 'REQUESTED');
        const pending=Object.values(state.incidents).filter(uncertain);
        if (pending.length) lines.push('待對帳（缺歷史時間） '+pending.map(x=>fault[x.type]?.[0] ?? x.type).join('、'));
        lines.push('起訖 '+m.started_at+' → '+m.recovered_at+'，持續 '+seconds+' 秒',
            '前後模式 '+previous.origin+' → '+mode,
            '其餘未解除項目 '+(open.map(x=>fault[x.type][0]).join('、') || '無'));
    }
    lines.push('建議 '+advice);
    // LINE 只放看得懂的短句，最多四行。上面的完整內容留在 job.detail，不送進 LINE。
    // 此函式會整段嵌入 Node-RED，文字對照須留在函式內。
    const [,hh,mm] = (m.time_valid && /T(\d\d):(\d\d)/.exec(m.timestamp)) || [];
    const hour = Number(hh);
    const clock = hh === undefined ? '時間還不知道' :
        (hour < 5 ? '半夜' : hour < 12 ? '早上' : hour < 13 ? '中午' : hour < 18 ? '下午' : '晚上')+
        ' '+(hour % 12 || 12)+':'+mm;
    // 事件不含當天日落時間，不能寫出或寫死。備援關燈可能在日落前，只有清晨才說快日出。
    const backup = '光線感應器沒反應，改看氣象署時間，現在'+
        (type === 'LAMP_ON' ? '已經日落' : hour < 12 ? '快日出了' : '還沒日落');
    const because = {SUNSET_REACHED:'天黑了',DARK_CONFIRMED:'天黑了',BRIGHT_CONFIRMED:'變亮了',
        CUTOFF_REACHED:'快天亮了',MANUAL:'有人按了開關',MANUAL_ENDED:'改回自動了',AUTO_OFF:'現在不用開燈',
        CWA_S0:backup,
        SAFETY_LOCK:'燈怪怪的',CLOCK_INVALID:'裝置的時間不準了',NO_USABLE_PAIR:'不知道幾點天黑'}[origin] ?? '還不知道';
    // 光學回饋仍亮，或關燈後沒有確認到滅，不能說已經關掉。
    const maybeLit = m.lamp_feedback === 'ON' || (type === 'LAMP_OFF' && m.lamp_feedback !== 'OFF');
    const blocked = m.control_strategy === 'BLOCKED';
    const dark = blocked ? ['燈先不會亮'] : [];
    // S0 事件的 lamp_command 即當輪備援判斷。事件沒有日出時間：五點前，或剛在 30 分鐘內
    // 因截止關燈，才能確定還沒日出（截止為日出前 30 分鐘）。其餘早上時段不猜，不寫狀態。
    const beforeDawn = hour < 5 || (hour < 12 && Object.values(state.incidents).some(x =>
        x.type === 'LAMP_OFF' && ['CUTOFF_REACHED','CWA_S0'].includes(x.reason) &&
        Date.parse(m.timestamp)-Date.parse(x.at) >= 0 && Date.parse(m.timestamp)-Date.parse(x.at) < 1800000));
    const lampNow = hh === undefined ? [] : m.lamp_command === 'ON' ? ['現在已經日落，燈會開著'] :
        hour >= 12 ? ['現在還沒日落，燈會關著'] : beforeDawn ? ['現在快日出了，燈會關著'] : [];
    // 恢復時的燈狀態須命令與光學回饋一致，否則不寫。
    const litNow = m.lamp_command !== m.lamp_feedback ? [] :
        [m.lamp_feedback === 'ON' ? '現在燈亮著，天亮就會關' : '現在燈關著，天黑就會亮'];
    const short = lamp && phase === 'CONFIRMED' ?
        [type === 'LAMP_ON' ? '🟢 燈亮了' : '⚪ 燈關了', clock, '因為：'+because] :
        recovered ? {
            AMBIENT_FAULT:['🟢 光線感應器好了',...(blocked ? ['但是燈還不能用，請去看看'] :
                m.mode === 'MANUAL' ? ['現在由人開燈關燈'] : ['恢復看天色開關燈',...litNow])],
            CWA_FAULT:['🟢 拿到日落時間了'],
            OFFLINE:['🟢 網路好了'],
            TIME_FAULT:['🟢 裝置的時間好了'],
            SCHEDULE_FAULT:['🟢 知道幾點天黑了'],
            LAMP_FAULT:['🟢 燈好了']
        }[type] : lamp || type === 'LAMP_FAULT' ? (maybeLit ?
            ['🔴 燈怪怪的，可能還亮著','還亮的話，先拔掉燈的插頭','再去看看燈和電線','弄好後，重新插電'] :
            ['🔴 燈怪怪的，先關掉了','請去看看燈和電線','弄好後，重新插電']) : {
            AMBIENT_FAULT:['🟡 光線感應器沒有反應',...(blocked ? ['現在不知道天色亮還是暗','燈先不會亮'] :
                m.mode === 'MANUAL' ? ['現在不知道天色亮還是暗','現在由人開燈關燈'] :
                ['已改看氣象署的日落時間',...lampNow]),'請去看看感應器的線有沒有掉'],
            CWA_FAULT:['🟡 拿不到日落時間',...dark,'請去看看網路'],
            OFFLINE:['🟡 網路斷掉了','請去看看網路和電線'],
            TIME_FAULT:['🔴 裝置的時間不準了',...dark,'請去看看網路'],
            SCHEDULE_FAULT:['🔴 不知道幾點天黑',...dark,'請找管理的人幫忙']
        }[type];
    // 新階段先取消仍排隊的舊通知，避免解除後送出舊警告。
    cancel(incident);
    const job = {key,incident,boot:m.boot_id,event_id:id,phase:noticePhase,mqtt_phase:phase,level,recipient_alias:alias,created:now,
        event_type:type,revision:rev,event_time:m.timestamp,command_id:m.command_id,
        reason:m.decision_reason,strategy:m.control_strategy,feedback:m.lamp_feedback,
        limits:m.limitations,source:m.normal_source,
        trigger,
        status:demo ? 'LINE_TEST' : 'MOCK_ONLY',outcome:'PENDING',attempts:[],retry_key:uuid(),
        body:JSON.stringify({to:alias,messages:[{type:'text',text:['測試中',...short].join('\n')}]}),
        detail:lines.join('\n')};
    state.jobs[key]=job;
    return {job};
}
module.exports = {register,bindBoot,belongsToBoot};
