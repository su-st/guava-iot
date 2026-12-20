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
    // 同一開機固定容量。滿時拒絕新命令，禁止淘汰後重用 ID。
    Receipt log[48]{};
    unsigned count=0;
    int64_t high=-1;
    Receipt denied{};
public:
    Receipt* check(const Order& o,int64_t now,Command& cmd) {
        denied={o};
        for (unsigned i=0;i<count;++i) {
            const auto& x=log[i].order;
            if (x.id!=o.id) continue;
            if (x.serial==o.serial && x.sent==o.sent && x.cmd.op==o.cmd.op &&
                x.cmd.expires==o.cmd.expires && x.cmd.lease==o.cmd.lease) return &log[i];
            denied.reason="ID_CONFLICT";
            return &denied;
        }
        if (o.serial<=high || count>=48) {
            denied.reason=count>=48?"LEDGER_FULL":"SEQUENCE";
            return &denied;
        }
        high=o.serial;
        auto& r=log[count++];
        r={o};
        if (!now || o.sent>now || now>=o.cmd.expires || (o.cmd.lease && now>=o.cmd.lease))
            r.reason="TIME";
        else cmd=o.cmd;
        return &r;
    }
};
struct Incoming {
    Kind kind;
    const char* bytes;
    int size,retain;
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
    struct PendingEvent { std::string body; bool critical=false; };
    // 一般事件八格。額外共用六格，讓已解除的事件能送出終態。
    static constexpr unsigned regular=8, capacity=regular+6;
    PendingEvent backlog[capacity]{};
    unsigned waiting=0;
    void remove(unsigned i) {
        for (;i+1<waiting;++i) backlog[i]=std::move(backlog[i+1]);
        backlog[--waiting]={};
    }
    void defer(std::string body,bool priority,bool recovered) {
        if (waiting==capacity || (waiting>=regular && !recovered)) {
            ++dropped;
            if (!priority) return;
            unsigned i=0;
            while (i<waiting && backlog[i].critical) ++i;
            if (i==waiting) return;
            remove(i);
        }
        backlog[waiting++]={std::move(body),priority};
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
    unsigned dropped=0,invalid=0;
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
        auto next=[&](int64_t now) {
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
                    // 無法安全辨認後續交易時不得繼續維持亮燈。
                    if (!std::strcmp(receipt->reason,"LEDGER_FULL")) app.inhibit();
                }
                if (schedule) waitClock.clear();
            }
            return command;
        };
        bool success=app.cycle(ms,sync,online,schedule?&pending:nullptr,[&](Transition t) {
            if (count<16) steps[count++]=t;
            else ++dropped;
        },next);
        if (schedule && pending.updated && app.version()==before) ++invalid;
        const auto now=app.time();
        const auto plan=app.plan();
        auto common=[&](JsonDocument& j,Kind k){
            base(j,k,now);
            if (app.version()<0) j["schedule_version"]=nullptr;
            else j["schedule_version"]=app.version();
            j["schedule_valid"]=plan.usable();
        };
        auto post=[&](Kind k,JsonDocument& j) {
            std::string body;
            if (j.overflowed() || measureJson(j)>route(k).limit ||
                !serializeJson(j,body)) { ++dropped; return; }
            if (k==Kind::Event) {
                if (!online || waiting || !send(k,body))
                    defer(std::move(body),j["severity"]=="CRITICAL" || j["phase"]=="RECOVERED",
                          j["phase"]=="RECOVERED");
            } else if (online && !send(k,body)) ++dropped;
        };
        if (receipt) {
            auto& r=*receipt;
            if (command.op!=Operation::None) {
                if (!success) { r.result="FAILED"; r.reason="DRIVER"; }
                else if (app.decision().command_accepted) {
                    r.result="APPLIED"; r.reason="TARGET_SET";
                }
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
        if (online) for (unsigned n=0;n<3 && waiting;++n) {
            if (!send(Kind::Event,backlog[0].body)) break;
            remove(0);
        }
        for (unsigned i=0;i<count;++i) {
            auto& t=steps[i];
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
                j["lamp_command"]=!std::strcmp(t.type,"LAMP_ON")?"ON":"OFF";
            }
            if (lamp && !actionId.empty()) j["command_id"]=actionId;
            else j["command_id"]=nullptr;
            j["action"]=lamp?t.type:"OBSERVE"; j["decision_reason"]=t.reason;
            j["basis"]=app.decision().normal_source; j["limitations"]=measured?"BENCH_ADC_ONLY":"MOCK_ADC_ONLY";
            j["notification_status"]="UNSENT";
            post(Kind::Event,j);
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
                    else j["error"]=nullptr;
                } else { detail(j,plan); sensors(j,ms); }
                post(k,j);
            }
        }
        return success;
    }
};
}
