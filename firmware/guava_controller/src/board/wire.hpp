#pragma once
#include <cstdint>
#include <cstring>
#include <algorithm>

namespace guava::board {
struct Backoff {
    int64_t due=0;
    int delayMs=1000;
    bool attempt(int64_t ms) {
        if (ms<due) return false;
        due=ms+delayMs;
        delayMs=std::min(delayMs*2,30000);
        return true;
    }
};
// 校時被拒後的重試。第一次立即放行，之後至少間隔 15 秒，避免持續異常時密集詢問。
struct Resync {
    bool wanted=false;
    int64_t due=0;
    void request() { wanted=true; }
    bool attempt(int64_t ms) {
        if (!wanted || ms<due) return false;
        wanted=false;
        due=ms+15000;
        return true;
    }
};
enum class Kind { Command, Schedule, Status, Event, Ack, Telemetry };
struct Route { const char* topic; int qos; bool retain; unsigned limit; };
#if defined(GUAVA_MEASURED) && defined(GUAVA_MOCK_ONLY)
#error "Measured and mock builds must be separate"
#endif
#ifdef GUAVA_MEASURED
#define GUAVA_PREFIX "guava/esp01/"
constexpr bool measured=true;
#else
#define GUAVA_PREFIX "guava/sim/esp01/"
constexpr bool measured=false;
#endif
constexpr const char* sourceName=measured?"measured":"simulation";
// 僅允許 C 私網聯測站的數字 IPv4 與專用埠，不接受 URL 內的帳密或路徑。
inline bool benchBroker(const char* uri) {
    if (!uri || std::strncmp(uri,"mqtt://",7)) return false;
    const char* p=uri+7;
    int a[4]{};
    for (int i=0;i<4;i++) {
        if (i && *p++!='.') return false;
        const char* start=p;
        while (*p>='0' && *p<='9') {
            if (p-start>=3 || (p!=start && *start=='0')) return false;
            a[i]=a[i]*10+*p++-'0';
        }
        if (p==start || a[i]>255) return false;
    }
    return !std::strcmp(p,":1884") && (a[0]==10 || (a[0]==192 && a[1]==168) ||
           (a[0]==172 && a[1]>=16 && a[1]<=31));
}
constexpr Route route(Kind k) {
    switch (k) {
        case Kind::Command: return {GUAVA_PREFIX "command",1,false,1024};
        case Kind::Schedule: return {GUAVA_PREFIX "schedule",1,true,4096};
        case Kind::Status: return {GUAVA_PREFIX "status",1,true,1024};
        case Kind::Event: return {GUAVA_PREFIX "event",1,false,4096};
        case Kind::Ack: return {GUAVA_PREFIX "ack",1,false,1024};
        case Kind::Telemetry: return {GUAVA_PREFIX "telemetry",0,false,2048};
    }
    return {nullptr,-1,false,0};
}
#undef GUAVA_PREFIX
constexpr int bufferBytes=4608;
static_assert(bufferBytes>=4096+71);

struct Fragment {
    uint32_t connection;
    int message, qos, retain; // -1 代表未知
    const char* topic;
    int topicSize, offset, total;
    const char* bytes;
    int size;
};
enum class Result { Reject, Partial, Complete };
class Inbox {
    char body[4096]{};
    uint32_t connection=0;
    int used=0,total=0,message=0,retain=-1;
    Kind kind=Kind::Command;
    static bool matches(const Fragment& f,Kind k) {
        auto s=route(k).topic;
        return f.topic && f.topicSize==int(std::strlen(s)) &&
               !std::memcmp(s,f.topic,f.topicSize);
    }
    Result reject() { used=0; return Result::Reject; }
public:
    void reset(uint32_t generation) { connection=generation; used=0; }
    // 回呼只在整包完成時同步取得借用的位元組。下游仍須做 JSON 與會話驗證。
    template<class Consume>
    Result accept(const Fragment& f,Consume consume,bool allowCommand=true) {
        if (!connection || f.connection!=connection || !f.bytes || f.size<=0 ||
            f.qos!=1 || f.message<=0 || f.topicSize<0 || f.offset<0 ||
            f.total<=0 || f.retain<0 || f.retain>1) return reject();
        if (f.offset==0) {
            used=0;
            if (matches(f,Kind::Schedule)) kind=Kind::Schedule;
            else if (allowCommand && matches(f,Kind::Command) && !f.retain) kind=Kind::Command;
            else return reject();
            if (unsigned(f.total)>route(kind).limit) return reject();
            total=f.total;
            message=f.message;
            retain=f.retain;
        } else if (!used || message!=f.message || total!=f.total || retain!=f.retain ||
                   (f.topicSize && !matches(f,kind))) return reject();
        if (f.offset!=used || f.size>total-used) return reject();
        std::memcpy(body+used,f.bytes,f.size);
        used+=f.size;
        if (used<total) return Result::Partial;
        used=0;
        consume(kind,body,total,retain);
        return Result::Complete;
    }
};

// 由同一控制工作依序消費 Wi-Fi、SNTP、MQTT 事件。失聯不清除 LocalClock。
class Link {
    bool wifi=false;
    uint32_t generation=0;
    unsigned granted=0;
    Inbox inbox;
public:
    void disconnected() {
        granted=0;
        generation=0;
        inbox.reset(0);
    }
    void wifiChanged(bool hasIp) {
        wifi=hasIp;
        if (!wifi) disconnected();
    }
    bool canSync() const { return wifi; }
    void connected(uint32_t session) {
        disconnected();
        if (wifi && session) {
            generation=session;
            inbox.reset(session);
        }
    }
    void suback(uint32_t session,Kind kind,int qos) {
        if (!generation || session!=generation) return;
        if (qos!=1) { disconnected(); return; }
        if (kind==Kind::Command) granted|=1;
        if (kind==Kind::Schedule) granted|=2;
    }
    bool ready() const { return granted==3; }
    template<class Consume>
    Result receive(const Fragment& f,Consume consume) {
        if (!generation || f.connection!=generation || !(granted&2)) return Result::Reject;
        // 排程可能在另一個 SUBACK 前到達。仍禁止提前接收命令。
        return inbox.accept(f,consume,ready());
    }
};
}
