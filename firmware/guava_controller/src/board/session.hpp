#pragma once
#include "runtime.hpp"
#include "soil.hpp"
#include "decode.hpp"
#include <ctime>

namespace guava::board {
inline std::string iso(int64_t value) {
    time_t local=static_cast<time_t>(value+28800);
    std::tm t{};
    char s[32]{};
    if (int64_t(local)!=value+28800 || !gmtime_r(&local,&t)) return {};
    std::strftime(s,sizeof s,"%Y-%m-%dT%H:%M:%S+08:00",&t);
    return s;
}
inline const char* light(Feedback v) {
    return v==Feedback::On?"ON":v==Feedback::Off?"OFF":v==Feedback::Pending?"PENDING":"UNKNOWN";
}
inline const char* health(Health h) {
    constexpr const char* names[]={"MISSING","VALID","SUSPECT","INVALID","STALE","RECOVERING"};
    return names[unsigned(h)];
}
struct Receipt {
    Order order;
    const char* result="REJECTED";
    const char* reason="POLICY";
    bool on=false, manual=false;
    Feedback feedback=Feedback::Unknown;
};
class Ledger {
    // 同一開機固定容量。滿時拒絕新的 ON，OFF 與 AUTO 改用單一保留欄，仍以序號防重放。
    static constexpr unsigned limit=128;
    // 平台以整秒發令，裝置時間也取整秒並可能因校時停住，容許命令略早於裝置時間。
    static constexpr int64_t skewS=2;
    Receipt log[limit]{}, tail{};
    unsigned count=0;
    int64_t high=-1;
    Receipt denied{};
public:
    Receipt* check(const Order& o,int64_t now,Command& cmd) {
        denied={o};
        for (unsigned i=0;i<=count;++i) {
            auto& kept=i<count?log[i]:tail;
            const auto& x=kept.order;
            if (x.id!=o.id) continue;
            if (x.serial==o.serial && x.sent==o.sent && x.cmd.op==o.cmd.op &&
                x.cmd.expires==o.cmd.expires && x.cmd.lease==o.cmd.lease) return &kept;
            denied.reason="ID_CONFLICT";
            return &denied;
        }
        const bool full=count>=limit;
        if (o.serial<=high || (full && o.cmd.op==Operation::On)) {
            denied.reason=o.serial<=high?"SEQUENCE":"LEDGER_FULL";
            return &denied;
        }
        high=o.serial;
        auto& r=full?tail:log[count++];
        r={o};
        if (!now || o.sent-now>skewS || now>=o.cmd.expires || (o.cmd.lease && now>=o.cmd.lease))
            r.reason="TIME";
        else {
            cmd=o.cmd;
            // 租期長度以發令時間為準。命令稍早到時同步平移，避免滿額租期被核心判為過長。
            if (cmd.lease && o.sent>now) cmd.lease-=o.sent-now;
        }
        return &r;
    }
};
struct Incoming {
    Kind kind;
    const char* bytes;
    int size,retain;
};
// 網頁手動 ON 的附加限制。預設值沿用原行為，展示站另行設定。OFF 與 AUTO 不受影響。
struct ManualPolicy {
    bool allowOn=true;
    int64_t limitS=-1;   // 發令到租期終點的上限秒數，負值不另限
    bool explain=false;  // 以具體原因取代 POLICY，供網頁說明
};
template<class Store>
class Session {
    Runtime<Store>& app;
    Identity cfg;
    Ledger ledger;
    int64_t seq=0,lastReport=-1;
    Transition steps[16]{};
    Snapshot pending{};
    std::string waitClock;
    int pendingRetain=0;
    bool wasOnline=false;
    // 六種故障與一筆操作。未送出的滿載新案只在仍在案時重試。
    static constexpr unsigned live=7, regular=8, capacity=regular+2*live;
    struct PendingEvent {
        std::string body;
        uint64_t id=0;
        bool critical=false, terminal=false, overflow=false;
    };
    PendingEvent backlog[capacity]{};
    unsigned waiting=0;
    uint64_t previous[live]{};
    uint64_t delivered[live]{};
    bool unresolved=false;
    bool forget(uint64_t id) {
        for(auto& n:delivered) if(n==id) { n=0; return true; }
        return false;
    }
    void remove(unsigned i) {
        for (;i+1<waiting;++i) backlog[i]=std::move(backlog[i+1]);
        backlog[--waiting]={};
    }
    unsigned opening(uint64_t id) const {
        for(unsigned i=0;i<waiting;++i)
            if(backlog[i].id==id && !backlog[i].terminal) return i;
        return waiting;
    }
    void defer(std::string body,const Transition& t) {
        const auto id=t.incident.serial;
        const bool terminal=t.revision>1;
        const unsigned first=opening(id);
        if (terminal && first==waiting && !forget(id)) {
            ++dropped; // 開案序列化失敗時也不發孤立終態
            return;
        }
        if (terminal && first<waiting && backlog[first].overflow) {
            // 平台未看到超額開案，不補歷史告警也不單發恢復。
            remove(first);
            ++dropped;
            return;
        }
        if (waiting==capacity) {
            // 壅塞時只淘汰整對皆未交付的歷史。已送開案的終態必須保留。
            for(unsigned i=0;i<waiting;++i) {
                if (!backlog[i].terminal) continue;
                unsigned j=opening(backlog[i].id);
                if (j<i) {
                    remove(i);
                    remove(j);
                    ++dropped;
                    break;
                }
            }
            if (waiting==capacity) { ++dropped; return; }
        }
        bool overflow=!terminal && waiting>=regular;
        backlog[waiting++]={std::move(body),id,!std::strcmp(t.severity,"CRITICAL"),terminal,overflow};
    }
    void reconcile(unsigned count) {
        for(auto& id:previous) {
            if (!id) continue;
            bool found=false;
            app.active([&](uint64_t n){ if(n==id) found=true; });
            for(unsigned i=0;i<count;++i)
                if(steps[i].incident.serial==id && steps[i].revision>1) found=true;
            if(!found) {
                // 未校時或時間回退，沒有可信終態。不能補造恢復時間。
                unresolved=true;
                forget(id);
                unsigned i=opening(id);
                if(i<waiting) remove(i);
            }
            id=0;
        }
        unsigned n=0;
        app.active([&](uint64_t id){ if(n<live) previous[n++]=id; });
    }
    // 只解釋核心已作出的拒絕，不參與判斷。
    const char* refusal(Operation op,int64_t now) const {
        const auto& s=app.state();
        if (s.locked) return "SAFETY_LOCK";
        if (!now) return "TIME";
        if (s.faults & Schedule) return "NO_SCHEDULE";
        if (op!=Operation::On) return "POLICY";
        if (s.ambient_failed || s.effective!=Health::Valid) return "AMBIENT_FAULT";
        if (s.manual==Operation::Off) return "MANUAL_OFF_ACTIVE";
        const auto plan=app.plan();
        const auto& w=plan.field.usable(now)?plan.field:plan.cwa;
        return s.closed || !w.contains(now)?"NOT_NIGHT":"POLICY";
    }
    std::string actionId;
    std::string eventId(uint64_t n) const {
        return "esp01-"+cfg.deviceBoot+"-"+std::to_string(n);
    }
    void base(JsonDocument& j,Kind kind,int64_t now) {
        j["kind"]=std::strrchr(route(kind).topic,'/')+1;
        j["schema_version"]="1.1"; j["data_source"]=sourceName;
        j["site_id"]="sim-site"; j["device_id"]="esp01";
        j["boot_id"]=cfg.deviceBoot; j["seq"]=++seq;
        j["time_valid"]=bool(now);
        if (now) j["timestamp"]=iso(now);
        else j["timestamp"]=nullptr;
    }
    void detail(JsonDocument& j,const Plan& p) {
        auto& d=app.decision();
        j["normal_source"]=d.normal_source;
        j["calibration_source"]="CWA";
        j["ambient_health"]=health(app.state().effective);
        j["mode"]=app.state().manual==Operation::None?"AUTO":"MANUAL";
        j["control_strategy"]=d.strategy;
        j["decision_reason"]=d.strategy;
        j["lamp_command"]=app.requested()?"ON":"OFF";
        j["lamp_feedback"]=light(app.frame().feedback);
        j["candidate_s1"]=nullptr; j["candidate_s2"]=nullptr;
        std::string config;
        const auto hex=p.settings.config_hex;
        for (size_t i=0;i+1<sizeof(p.settings.config_hex) && hex[i] && hex[i+1];i+=2) {
            char pair[]={hex[i],hex[i+1],0};
            config+=char(std::strtoul(pair,nullptr,16));
        }
        j["config_version"]=config.empty()?std::string("NO_CONFIG"):config;
    }
    void sensors(JsonDocument& j,int64_t ms) {
        auto& f=app.frame();
        auto age=j["channel_age_ms"].to<JsonObject>();
        auto channels=j["channel_health"].to<JsonObject>();
        auto channel=[&](const char* name,const Sample& sample,Health h,const char* raw){
            bool good=h==Health::Valid && sample.health==Health::Valid &&
                      std::isfinite(sample.value) && sample.sampled_ms>=0 && sample.sampled_ms<=ms;
            if (raw && good && (sample.value<0 || sample.value>16777216 ||
                                std::floor(sample.value)!=sample.value)) good=false;
            if (raw) {
                if (good) j[raw]=int(sample.value);
                else j[raw]=nullptr;
            }
            if (good) age[name]=ms-sample.sampled_ms;
            else age[name]=nullptr;
            if (std::strcmp(name,"ambient")) channels[name]=health(!good && h==Health::Valid?Health::Invalid:h);
            return good;
        };
        bool ok=channel("ambient",f.ambient,app.state().effective,"ambient_raw");
        j["ambient_sensor_ok"]=ok;
        if (!ok && app.state().effective==Health::Valid) j["ambient_health"]="INVALID";
        channel("lamp",f.lamp,f.lamp.health,"lamp_sensor_raw");
        bool soilOk=channel("soil",f.soil,f.soil.health,"soil_raw");
        const auto& t=f.temperature;
        const auto& h=f.humidity;
        auto dh=t.health!=Health::Valid?t.health:h.health;
        if (dh==Health::Valid && (!std::isfinite(h.value) || h.value<0 || h.value>100 ||
            t.sampled_ms!=h.sampled_ms)) dh=Health::Invalid;
        if (channel("dht",t,dh,nullptr)) {
            j["temperature_c"]=t.value; j["humidity_pct"]=h.value;
        } else { j["temperature_c"]=nullptr; j["humidity_pct"]=nullptr; }
        j["ambient_lux"]=nullptr; j["ambient_lux_estimated"]=nullptr;
        j["lux_model_version"]=nullptr; j["lux_reference_type"]=nullptr;
        float pct;
        if (soilOk && soil.relative(f.soil,pct)) j["soil_relative_pct"]=pct;
        else j["soil_relative_pct"]=nullptr;
        j["lux_estimate_valid"]=false;
        j["lamp_sensor_role"]="LAMP_FEEDBACK"; j["ambient_aux_valid"]=false;
        j["firmware_version"]=measured?"board-bench-v2.1":"board-mock-v2.1";
    }
public:
    unsigned queued() const { return waiting; }
    unsigned dropped=0,invalid=0;
    ManualPolicy manual{};
    const SoilProfile soil;
    Session(Runtime<Store>& r,Identity id,SoilProfile profile={}):app(r),cfg(id),soil(profile) {}
    std::string will() {
        JsonDocument j;
        base(j,Kind::Status,0);
        j["online"]=false; j["uptime_ms"]=0; j["time_source"]="UNKNOWN";
        j["schedule_version"]=nullptr; j["schedule_valid"]=false;
        j["active_event_ids"].to<JsonArray>(); j["error"]="LOST";
        std::string body;
        if (!j.overflowed()) serializeJson(j,body);
        return body;
    }
    template<class Send>
    bool tick(int64_t ms,int64_t sync,bool online,const Incoming* rx,Send send) {
        unsigned count=0;
        Receipt* receipt=nullptr;
        Command command{};
        bool reconnect=online && !wasOnline;
        wasOnline=online;
        if (!online) waitClock.clear();
        bool retry=!rx && online && !waitClock.empty();
        bool schedule=retry || (rx && rx->kind==Kind::Schedule);
        if (schedule) pending={};
        auto before=app.version();
        bool seen=false;
        auto next=[&](int64_t now) {
            seen=true;
            if (schedule && !now) {
                // 校時前只暫存一份排程，命令絕不延後執行。
                if (rx && online && rx->bytes && rx->size>0 && rx->size<=4096) {
                    waitClock.assign(rx->bytes,rx->size);
                    pendingRetain=rx->retain;
                }
                return command;
            }
            if (rx || retry) {
                Incoming cached{Kind::Schedule,waitClock.data(),int(waitClock.size()),pendingRetain};
                const Incoming& in=retry?cached:*rx;
                Order order;
                if ((!online && !schedule) || !decode(in.kind,in.bytes,in.size,in.retain,cfg,now,pending,order)) {
                    ++invalid;
                    pending={};
                } else if (!schedule) {
                    receipt=ledger.check(order,now,command);
                    if (command.op==Operation::On) {
                        const char* why=!manual.allowOn?"MANUAL_DISABLED":
                            manual.limitS>=0 && order.cmd.lease-order.sent>manual.limitS?"LEASE_LIMIT":nullptr;
                        if (why) { command={}; receipt->reason=manual.explain?why:"POLICY"; }
                    }
                }
                if (schedule) waitClock.clear();
            }
            return command;
        };
        bool success=app.cycle(ms,sync,online,schedule?&pending:nullptr,[&](Transition t) {
            if (count<16) steps[count++]=t;
            else ++dropped;
        },next);
        if (!seen && online && rx && rx->kind==Kind::Command) {
            // 停機鎖定時不進入控制，仍須明確拒絕，不能讓網頁只看到逾時。
            Order order;
            Command unused{};
            if (decode(rx->kind,rx->bytes,rx->size,rx->retain,cfg,0,pending,order)) {
                receipt=ledger.check(order,0,unused);
                if (!std::strcmp(receipt->reason,"TIME")) receipt->reason="SAFETY_LOCK";
            } else ++invalid;
        }
        if (schedule && pending.updated && app.version()==before) ++invalid;
        const auto now=app.time();
        const auto plan=app.plan();
        auto common=[&](JsonDocument& j,Kind k){
            base(j,k,now);
            if (app.version()<0) j["schedule_version"]=nullptr;
            else j["schedule_version"]=app.version();
            j["schedule_valid"]=plan.usable();
        };
        auto post=[&](Kind k,JsonDocument& j,const Transition* step=nullptr) {
            std::string body;
            if (j.overflowed() || measureJson(j)>route(k).limit ||
                !serializeJson(j,body)) { ++dropped; return; }
            if (step) defer(std::move(body),*step);
            else if (online && !send(k,body)) ++dropped;
        };
        if (receipt) {
            auto& r=*receipt;
            if (command.op!=Operation::None) {
                if (!success) { r.result="FAILED"; r.reason="DRIVER"; }
                else if (app.decision().command_accepted) {
                    r.result="APPLIED"; r.reason="TARGET_SET";
                } else if (manual.explain) r.reason=refusal(command.op,app.time());
            }
            if (command.op!=Operation::None || !std::strcmp(r.result,"REJECTED")) {
                r.manual=app.state().manual!=Operation::None;
                r.on=app.requested(); r.feedback=app.frame().feedback;
            }
            JsonDocument j;
            base(j,Kind::Ack,now);
            j["command_id"]=r.order.id; j["result"]=r.result; j["reason"]=r.reason;
            j["mode"]=r.manual?"MANUAL":"AUTO"; j["lamp_command"]=r.on?"ON":"OFF";
            j["lamp_feedback"]=light(r.feedback);
            post(Kind::Ack,j);
        }
        // ACK 先行，每輪限量補送，保持同案修訂順序，不為網路阻塞控制。
        reconcile(count);
        for (unsigned i=0;i<count;++i) {
            auto& t=steps[i];
            // 驅動拒絕時動作從未生效，直接以失敗結案，不留下契約不收的 REQUESTED。
            if (!success && !std::strcmp(t.phase,"REQUESTED")) {
                t.phase="FAILED"; t.severity="WARNING"; t.reason="DRIVER_REJECTED";
            }
            JsonDocument j;
            common(j,Kind::Event);
            detail(j,plan);
            j["event_id"]=eventId(t.incident.serial); j["revision"]=t.revision;
            j["event_type"]=t.type; j["phase"]=t.phase; j["severity"]=t.severity;
            if (now && t.incident.timed) j["started_at"]=iso(t.incident.started);
            else j["started_at"]=nullptr;
            if (!std::strcmp(t.phase,"RECOVERED")) j["recovered_at"]=iso(now);
            else j["recovered_at"]=nullptr;
            bool lamp=!std::strcmp(t.type,"LAMP_ON") || !std::strcmp(t.type,"LAMP_OFF");
            if (lamp) {
                if (t.revision==1) actionId=receipt && app.decision().command_accepted?receipt->order.id:"";
                // 失敗時可能已切回保護關閉，保留 common 寫入的實際命令。
                if (std::strcmp(t.phase,"FAILED")) j["lamp_command"]=!std::strcmp(t.type,"LAMP_ON")?"ON":"OFF";
            }
            if (lamp && !actionId.empty()) j["command_id"]=actionId;
            else j["command_id"]=nullptr;
            j["action"]=lamp?t.type:"OBSERVE"; j["decision_reason"]=t.reason;
            j["basis"]=app.decision().normal_source; j["limitations"]=measured?"BENCH_ADC_ONLY":"MOCK_ADC_ONLY";
            j["notification_status"]="UNSENT";
            post(Kind::Event,j,&t);
        }
        if (online) for (unsigned n=0;n<3 && waiting;++n) {
            unsigned pick=0;
            for(unsigned i=0;i<waiting;++i)
                if(backlog[i].critical) { pick=i; break; }
            // 限制只成功送出開案的慢連線，保留七個新案的空間。
            if (waiting>=regular+live) {
                for(unsigned i=0;i<waiting;++i)
                    if(backlog[i].terminal && opening(backlog[i].id)==waiting) { pick=i; break; }
            }
            const auto& item=backlog[pick];
            if (!send(Kind::Event,item.body)) break;
            if(!item.terminal) {
                for(auto id:previous) if(id==item.id) {
                    for(auto& slot:delivered) if(!slot) { slot=id; break; }
                    break;
                }
            }
            remove(pick);
        }
        if (lastReport<0 || reconnect || ms-lastReport>=10000 || count || receipt || (schedule && now)) {
            lastReport=ms;
            for (Kind k:{Kind::Status,Kind::Telemetry}) {
                JsonDocument j;
                common(j,k);
                j["uptime_ms"]=ms;
                j["time_source"]=now?"LOCAL":"UNKNOWN";
                if (k==Kind::Status) {
                    j["online"]=online;
                    auto a=j["active_event_ids"].to<JsonArray>();
                    app.active([&](uint64_t id){ a.add(eventId(id)); });
                    if (!success || app.blocked()) j["error"]="LOCKED";
                    else if (dropped) j["error"]="OUTBOX_GAP";
                    else if (unresolved) j["error"]="RECONCILE";
                    else if (app.readOnly()) j["error"]="READ_ONLY";
                    else j["error"]=nullptr;
                } else { detail(j,plan); sensors(j,ms); }
                post(k,j);
            }
        }
        return success;
    }
};
}
