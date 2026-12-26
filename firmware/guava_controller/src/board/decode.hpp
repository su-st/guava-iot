#pragma once
#include <ArduinoJson.h>
#include <cstdio>
#include <string>
#include <cmath>
#include <cstdlib>
#include "wire.hpp"
#include "../core/planner.hpp"

namespace guava::board {
using Obj=JsonObjectConst;
using Val=JsonVariantConst;
struct Identity {
    std::string deviceBoot, hostBoot;
    int ttl, lease;
    std::string approvedConfig="";
};
inline bool ident(const std::string& id) {
    return !id.empty() && id.size()<=80 &&
        id.find_first_not_of("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz_-")==std::string::npos;
}
// 僅接收聯測用的無跳脫 ASCII 欄位。ArduinoJson 會覆蓋重複鍵，先獨立檢查結構。
class Syntax {
    const char *p,*end;
    void space() { while (p<end && (*p==' ' || *p=='\r' || *p=='\n' || *p=='\t')) ++p; }
    bool take(char c) { space(); if (p==end || *p!=c) return false; ++p; return true; }
    bool quoted() {
        if (!take('"')) return false;
        while (p<end && *p!='"') {
            if (*p<' ' || *p>'~' || *p=='\\') return false;
            ++p;
        }
        return take('"');
    }
    bool digits() {
        auto start=p;
        while (p<end && *p>='0' && *p<='9') ++p;
        return p!=start;
    }
    bool value(int depth) {
        space();
        if (!depth || p==end) return false;
        if (*p=='"') return quoted();
        if (*p=='{' || *p=='[') {
            bool obj=*p++=='{';
            char stop=obj?'}':']';
            if (take(stop)) return true;
            do {
                if (obj) {
                    space();
                    auto key=p;
                    if (!quoted()) return false;
                    bool offset=p-key==12 && !std::memcmp(key,"\"offset_min\"",12);
                    if (!take(':')) return false;
                    if (offset) { space(); offsetStart=p; }
                    ++keys;
                }
                if (!value(depth-1)) return false;
            } while (take(','));
            return take(stop);
        }
        for (auto token:{"null","true","false"}) {
            auto n=std::strlen(token);
            if (size_t(end-p)>=n && !std::memcmp(p,token,n)) { p+=n; return true; }
        }
        if (*p=='-') ++p;
        if (p<end && *p=='0') ++p;
        else if (!digits()) return false;
        if (p<end && *p=='.') { ++p; if (!digits()) return false; }
        if (p<end && (*p=='e' || *p=='E')) {
            ++p;
            if (p<end && (*p=='+' || *p=='-')) ++p;
            if (!digits()) return false;
        }
        return true;
    }
    int keys=0;
public:
    const char* offsetStart=nullptr;
    Syntax(const char* data,int length):p(data),end(data+length) {}
    bool valid(int count) { if (!value(6)) return false; space(); return p==end && keys==count; }
};
inline bool shape(Obj m,std::initializer_list<const char*> names) {
    if (m.size()!=names.size()) return false;
    for (auto k:names) if (!m[k].is<JsonVariantConst>()) return false;
    return true;
}
inline bool natural(Val v) { return v.is<int64_t>() && v.as<int64_t>()>=0; }
inline bool nonempty(Val v) { return v.is<const char*>() && *v.as<const char*>(); }
// 由民用日期換算臺北時間，不修改系統 TZ，不依賴主機 time_t 寬度。
inline int64_t stamp(Val v,bool dateOnly=false) {
    if (!v.is<const char*>()) return 0;
    std::string s=v.as<const char*>();
    if (!dateOnly && s.size()>25 && s[19]=='.' && s.size()>=27 &&
        s.find_first_not_of('0',20)==s.size()-6) s.erase(19,s.size()-25);
    if (s.size()!=(dateOnly?10u:25u) || s[4]!='-' || s[7]!='-' ||
        (!dateOnly && (s[10]!='T'||s[13]!=':'||s[16]!=':'||s.substr(19)!="+08:00"))) return 0;
    auto num=[&](int k) {
        if (s[k]<'0'||s[k]>'9'||s[k+1]<'0'||s[k+1]>'9') return -1;
        return (s[k]-'0')*10+s[k+1]-'0';
    };
    int y=num(0)*100+num(2),m=num(5),d=num(8);
    int h=dateOnly?0:num(11),mi=dateOnly?0:num(14),sec=dateOnly?0:num(17);
    if (num(2)<0 || y<2000 || y>2099 || m<1 || m>12 || h<0 || h>23 || mi<0 || mi>59 || sec<0 || sec>59) return 0;
    int days[]={31,28+(y%4==0),31,30,31,30,31,31,30,31,30,31};
    if (d<1 || d>days[m-1]) return 0;
    int count=365*(y-2000)+(y-1997)/4+d-1;
    for (int j=1;j<m;++j) count+=days[j-1];
    return 946684800LL+86400LL*count+(h-8)*3600+mi*60+sec;
}
inline bool solar(Obj d,bool field,int64_t day,Solar& out) {
    auto ok=d[field?"calc_valid":"cwa_valid"];
    auto rise=d[field?"calc_sunrise":"cwa_sunrise"],set=d[field?"calc_sunset":"cwa_sunset"];
    auto src=d[field?"calc_source":"cwa_source"];
    if (!ok.is<bool>()) return false;
    if (!ok.as<bool>()) return src.isNull() && rise.isNull() && set.isNull();
    out={stamp(rise),stamp(set)};
    return src==(field?"FIELD":"A-B0062-001") && day<=out.rise && out.rise<out.set && out.set<day+86400;
}
inline bool parseSchedule(Obj m,int64_t now,Snapshot& s,const char* token,const char* end) {
    if (!shape(m,{"schema_version","device_id","site_id","data_source","boot_id","seq","timestamp","time_valid",
        "kind","schedule_version","timezone","source","updated_at","valid_until","days","config_version",
        "calibration","threshold","lux_model_version"}) || m["timezone"]!="Asia/Taipei" ||
        (!measured && m["source"]!="SIMULATION") || !natural(m["schedule_version"]) || !nonempty(m["config_version"]) ||
        (!m["lux_model_version"].isNull() && !nonempty(m["lux_model_version"]))) return false;
    s={};
    s.version=m["schedule_version"].as<int64_t>();
    s.sent=stamp(m["timestamp"]); s.updated=stamp(m["updated_at"]); s.expires=stamp(m["valid_until"]);
    auto days=m["days"].as<JsonArrayConst>();
    if (!now || !s.updated || s.updated>s.sent || s.sent>now || now>=s.expires || days.size()!=3) return false;
    for (int j=0;j<3;++j) {
        auto d=days[j].as<Obj>();
        auto& a=s.days[j];
        a.start=stamp(d["date"],true);
        if (!shape(d,{"date","calc_valid","cwa_valid","rise_diff_min","set_diff_min","calc_sunrise","calc_sunset","calc_source","cwa_sunrise","cwa_sunset","cwa_source"}) ||
            a.start!=taipeiStart(s.updated)+(j-1)*86400 ||
            !solar(d,true,a.start,a.field) || !solar(d,false,a.start,a.cwa)) return false;
        auto delta=[&](Val v,int64_t diff) {
            if (!a.field.rise || !a.cwa.rise) return v.isNull();
            return v.is<double>() && std::abs(v.as<double>()-double(diff)/60)<1e-6;
        };
        if (!delta(d["rise_diff_min"],a.field.rise-a.cwa.rise) ||
            !delta(d["set_diff_min"],a.field.set-a.cwa.set)) return false;
    }
    if (measured) {
        bool field=false,official=false;
        for (const auto& day:s.days) {
            field|=day.field.set!=0;
            official|=day.cwa.set!=0;
        }
        if ((!field && !official) || m["source"]!=(field?(official?"FIELD+CWA":"FIELD"):"CWA")) return false;
    }
    auto t=m["threshold"].as<Obj>();
    std::string cfg=m["config_version"].as<const char*>();
    if (!shape(t,{"unit","direction","on_below","off_above","valid_min","valid_max","version"}) ||
        cfg.size()>128 || t["unit"]!="ADC" || t["version"]!=cfg.c_str() ||
        (t["direction"]!="BRIGHTER_LOW" && t["direction"]!="BRIGHTER_HIGH")) return false;
    for (auto k:{"valid_min","on_below","off_above","valid_max"})
        if (!natural(t[k]) || t[k].as<int64_t>()>16777216) return false;
    if (measured && (t["direction"]!="BRIGHTER_LOW" || t["valid_max"].as<int>()>4095 ||
        !strncasecmp(cfg.c_str(),"sim-",4) || !strncasecmp(cfg.c_str(),"replay-",7))) return false;
    auto& z=s.settings;
    z.minimum=t["valid_min"]; z.maximum=t["valid_max"]; z.low=t["on_below"]; z.high=t["off_above"];
    z.inverted=t["direction"]=="BRIGHTER_LOW";
    for (size_t i=0;i<cfg.size();++i) std::snprintf(z.config_hex+2*i,3,"%02x",unsigned(cfg[i]));
    if (!(z.minimum<=z.low && z.low<z.high && z.high<=z.maximum)) return false;
    auto c=m["calibration"].as<Obj>();
    auto& f=z.forecast;
    f.target=stamp(c["target_date"],true); f.frozen=stamp(c["frozen_at"]);
    auto dates=c["training_dates"].as<JsonArrayConst>();
    if (!shape(c,{"target_date","cal_version","training_dates","n","frozen_at","offset_min","predicted_dark","predicted_ready","valid","normal_source","calibration_source","s1_ready"}) ||
        !nonempty(c["cal_version"]) || !c["valid"].is<bool>() || !natural(c["n"]) || dates.isNull() ||
        dates.size()>3 || dates.size()!=c["n"].as<uint64_t>() || c["calibration_source"]!="CWA" ||
        !f.frozen || f.frozen>s.updated || f.target<s.days[0].start || f.target>s.days[2].start ||
        now>=s.days[2].start+86400) return false;
    for (size_t a=0;a<dates.size();++a) {
        auto v=stamp(dates[a],true);
        if (!v || v>=f.target) return false;
        for (size_t b=0;b<a;++b) if (v==stamp(dates[b],true)) return false;
    }
    if (c["normal_source"]=="FIELD") f.source=NormalSource::Field;
    else if (c["normal_source"]=="CWA") f.source=NormalSource::Cwa;
    else if (c["normal_source"]!="NONE") return false;
    if (!c["valid"].as<bool>()) return c["offset_min"].isNull() && c["predicted_dark"].isNull() &&
        c["predicted_ready"].isNull() && c["s1_ready"].isNull();
    f.dark=stamp(c["predicted_dark"]); f.ready=stamp(c["predicted_ready"]); f.s1=stamp(c["s1_ready"]);
    // ArduinoJson 會將部分短數字存為 float（如 -1.05）。從已核對的 JSON
    // 數字重新讀成 double，避免轉為秒後跨越整秒邊界。
    if (!token || !c["offset_min"].is<double>()) return false;
    auto finish=token;
    while (finish<end && std::strchr("-+0123456789.eE",*finish)) ++finish;
    std::string number(token,finish);
    char* tail=nullptr;
    f.offset_min=std::strtod(number.c_str(),&tail);
    if (number.empty() || tail!=number.c_str()+number.size()) return false;
    const auto& target=s.days[(f.target-s.days[0].start)/86400];
    return dates.size()==3 && c["offset_min"].is<double>() &&
           matchesDark(f.dark,target.cwa.set,f.offset_min) && f.ready && f.s1;
}
struct Order {
    std::string id;
    int64_t serial=0, sent=0;
    Command cmd{};
};
inline bool decode(Kind k,const char* data,int size,int retain,const Identity& cfg,
                   int64_t now,Snapshot& s,Order& order) {
    bool cmd=k==Kind::Command;
    if ((!cmd && k!=Kind::Schedule) || !data || size<=0 || unsigned(size)>route(k).limit ||
        retain<0 || retain>1 || (cmd && retain) || !ident(cfg.deviceBoot) || !ident(cfg.hostBoot)) return false;
    Syntax syntax(data,size);
    if (!syntax.valid(cmd?15:19+33+12+7)) return false;
    JsonDocument doc;
    if (deserializeJson(doc,data,size,DeserializationOption::NestingLimit(6)) || doc.overflowed()) return false;
    auto m=doc.as<Obj>();
    if (m["schema_version"]!="1.1" || m["device_id"]!="esp01" || m["site_id"]!="sim-site" ||
        m["data_source"]!=sourceName || m["boot_id"]!=cfg.hostBoot.c_str() || !natural(m["seq"]) ||
        !m["time_valid"].is<bool>() || !m["time_valid"].as<bool>() || !stamp(m["timestamp"])) return false;
    if (measured && (cfg.deviceBoot==cfg.hostBoot || cfg.deviceBoot=="sim-01" ||
        cfg.hostBoot=="host-1" || cfg.deviceBoot=="host-1" || cfg.hostBoot=="sim-01" ||
        (!cmd && (!ident(cfg.approvedConfig) || m["config_version"]!=cfg.approvedConfig.c_str())))) return false;
    if (!cmd) return m["kind"]=="schedule" && parseSchedule(m,now,s,syntax.offsetStart,data+size);
    if (!shape(m,{"schema_version","device_id","site_id","data_source","boot_id","seq","timestamp","time_valid",
        "kind","target_boot_id","command_id","command_seq","operation","expires_at","lease_until"}) ||
        m["kind"]!="command" || m["target_boot_id"]!=cfg.deviceBoot.c_str() ||
        !natural(m["command_seq"]) || !nonempty(m["command_id"])) return false;
    order={};
    order.id=m["command_id"].as<const char*>();
    order.serial=m["command_seq"].as<int64_t>(); order.sent=stamp(m["timestamp"]);
    order.cmd.expires=stamp(m["expires_at"]);
    if (!ident(order.id) || !order.cmd.expires || order.cmd.expires<=order.sent ||
        order.cmd.expires-order.sent>cfg.ttl) return false;
    if (m["operation"]=="AUTO") {
        order.cmd.op=Operation::Auto;
        return m["lease_until"].isNull();
    }
    if (m["operation"]=="ON") order.cmd.op=Operation::On;
    else if (m["operation"]=="OFF") order.cmd.op=Operation::Off;
    else return false;
    order.cmd.lease=stamp(m["lease_until"]);
    return order.cmd.lease>order.sent && order.cmd.lease-order.sent<=cfg.lease;
}
}
