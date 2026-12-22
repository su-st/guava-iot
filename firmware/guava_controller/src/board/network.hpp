#pragma once
#include "session.hpp"
#include "esp_ports.hpp"
#include <atomic>
#include <memory>
#include <new>

namespace guava::board {
// 只接收呼叫端持有的實驗網路設定。無預設 SSID、密碼、伺服器或正式 topic。
struct Lab {
    const char *ssid,*pass,*ntp,*broker,*clientId;
    Identity identity;
    ClockPolicy clock;
    const char *user=nullptr,*password=nullptr;
};

// MQTT 回呼在 SDK 工作執行緒內，只組包及排隊。控制端不在回呼中存檔或致動。
class Network {
    struct Message {
        Kind k;
        uint32_t epoch;
        std::string body;
        int retain;
    };
    esp_mqtt_client_handle_t client=nullptr;
    QueueHandle_t incoming=nullptr, outgoing=nullptr;
    inline static QueueHandle_t synced=nullptr;
    const Lab* lab=nullptr;
    Link link;
    Backoff wifiRetry,clientRetry;
    Resync timeRetry;
    int cmd=-1,solar=-1;
    uint32_t epoch=0;
    std::atomic<uint32_t> current{0};
    std::atomic<bool> subscribed{false};
    std::atomic<bool> running{false};
    bool wifi=false;
    std::string lastWill;
    static void syncCallback(timeval* tv) {
        if (tv && synced) {
            auto seconds=syncSeconds(*tv);
            if (seconds) xQueueOverwrite(synced,&seconds);
        }
    }
    static void dispatch(void* ctx,esp_event_base_t,int32_t,void* event) {
        static_cast<Network*>(ctx)->handle(*static_cast<esp_mqtt_event_t*>(event));
    }
    void reset() {
        subscribed=false;
        current=0;
        link.disconnected();
    }
    void handle(esp_mqtt_event_t& e) {
        switch (e.event_id) {
        case MQTT_EVENT_CONNECTED:
            reset();
            if (++epoch==0) ++epoch;
            link.wifiChanged(true);
            link.connected(epoch);
            current=epoch;
            solar=esp_mqtt_client_subscribe(client,route(Kind::Schedule).topic,1);
            cmd=esp_mqtt_client_subscribe(client,route(Kind::Command).topic,1);
            if (solar<=0 || cmd<=0 || cmd==solar) reset();
            break;
        case MQTT_EVENT_SUBSCRIBED:
            if (e.msg_id!=cmd && e.msg_id!=solar) break;
            // 不把訂閱請求的 QoS 當成實際授權；缺少或降級的回覆不放行。
            if (!e.data || e.data_len!=1 || e.data[0]!=1) { reset(); break; }
            link.suback(epoch,e.msg_id==cmd?Kind::Command:Kind::Schedule,1);
            subscribed=link.ready();
            break;
        case MQTT_EVENT_DISCONNECTED:
        case MQTT_EVENT_ERROR:
            reset();
            break;
        case MQTT_EVENT_DATA:
            if (link.receive(fragment(epoch,e),[&](Kind k,const char* data,int n,int retain){
                auto p=new(std::nothrow) Message{k,epoch,std::string(data,n),retain};
                if (!p || xQueueSend(incoming,&p,0)!=pdTRUE) { delete p; ++losses; }
            })==Result::Reject) ++invalid;
            break;
        default: break;
        }
    }
    static void tx(void* ctx) {
        auto& net=*static_cast<Network*>(ctx);
        while (true) {
            Message* item=nullptr;
            if (xQueueReceive(net.outgoing,&item,portMAX_DELAY)!=pdTRUE) continue;
            std::unique_ptr<Message> packet(item);
            auto r=route(item->k);
            // 同次開機的歷史事件跨重連仍有效。SDK 暫時無空間時只讓傳送任務等待。
            // 過期的狀態、遙測及 ACK 不跨會話重送。
            for (;;) {
                if (net.ready() && (item->k==Kind::Event || item->epoch==net.current.load()) &&
                    esp_mqtt_client_get_outbox_size(net.client)+int(item->body.size())+71<=16384 &&
                    esp_mqtt_client_enqueue(net.client,r.topic,item->body.data(),item->body.size(),
                                            r.qos,r.retain,true)>=0) break;
                if (item->k!=Kind::Event) { ++net.losses; break; }
                vTaskDelay(pdMS_TO_TICKS(100));
            }
        }
    }
    bool startClient() {
        esp_mqtt_client_config_t config{};
        if (!options(config,lastWill.data(),lastWill.size())) return false;
        config.uri=lab->broker;
        config.client_id=lab->clientId;
        if (measured) {
            config.username=lab->user;
            config.password=lab->password;
        }
        client=esp_mqtt_client_init(&config);
        if (!client) return false;
        if (esp_mqtt_client_register_event(client,MQTT_EVENT_ANY,dispatch,this)!=ESP_OK ||
            esp_mqtt_client_start(client)!=ESP_OK) {
            esp_mqtt_client_destroy(client);
            client=nullptr;
            return false;
        }
        running=true;
        return true;
    }
public:
    std::atomic<unsigned> invalid{0},losses{0};
    // 只在測試站啟動一次；不接受正式裝置與固定範例開機識別。
    bool begin(const Lab& settings,std::string offline) {
        if (lab || settings.clock.earliest<=0 || settings.clock.latest>2147454847 ||
            settings.clock.earliest>=settings.clock.latest || settings.clock.ttl<=0 ||
            settings.clock.max_jump<0 || settings.identity.ttl<=0 || settings.identity.ttl>60 ||
            settings.identity.lease<=0 || settings.identity.lease>900 ||
            !settings.ssid || !*settings.ssid || !settings.pass || !settings.ntp ||
            !*settings.ntp || !settings.clientId || !*settings.clientId || !settings.broker ||
            std::strncmp(settings.broker,"mqtt://",7) || std::strchr(settings.broker,'@') ||
            !ident(settings.identity.hostBoot) || offline.empty()) return false;
        if (measured) {
            auto& id=settings.identity;
            if (!settings.user || !*settings.user || !settings.password || !*settings.password ||
                !*settings.pass || !ident(id.deviceBoot) || id.hostBoot==id.deviceBoot ||
                id.hostBoot=="host-1" || id.hostBoot=="sim-01" || id.hostBoot=="test-host" ||
                !benchBroker(settings.broker)) return false;
        }
        lastWill=std::move(offline);
        incoming=xQueueCreate(4,sizeof(Message*));
        outgoing=xQueueCreate(8,sizeof(Message*));
        synced=xQueueCreate(1,sizeof(int64_t));
        if (!incoming || !outgoing || !synced ||
            xTaskCreate(tx,"guava-tx",4096,this,1,nullptr)!=pdPASS) return false;
        lab=&settings;
        WiFi.persistent(false);
        WiFi.mode(WIFI_STA);
        WiFi.setAutoReconnect(false);
        return true;
    }
    int64_t poll(int64_t ms) {
        if (!lab) return 0;
        if (!associated()) {
            if (wifi) { subscribed=false; current=0; xQueueReset(synced); }
            wifi=false;
            if (wifiRetry.attempt(ms)) WiFi.begin(lab->ssid,lab->pass);
            return 0;
        }
        if (!wifi) {
            wifi=true;
            wifiRetry={};
            bindSync(syncCallback);
            configTime(0,0,lab->ntp);
        }
        if (!running && clientRetry.attempt(ms)) startClient();
        if (timeRetry.attempt(ms)) sntp_restart();
        int64_t seconds=0;
        xQueueReceive(synced,&seconds,0);
        return seconds;
    }
    void resync() { timeRetry.request(); }
    bool ready() const { return running && current && subscribed; }
    bool send(Kind k,const std::string& body) {
        if (!ready() || k==Kind::Command || k==Kind::Schedule ||
            body.empty() || body.size()>route(k).limit) return false;
        if (k==Kind::Telemetry && uxQueueSpacesAvailable(outgoing)<3) return false;
        auto p=new(std::nothrow) Message{k,current.load(),body,0};
        if (p && xQueueSend(outgoing,&p,0)==pdTRUE) return true;
        delete p;
        return false;
    }
    template<class Run>
    void receive(Run run) {
        Message* item=nullptr;
        // 已訂閱的 retained schedule 可先到，等待兩個 SUBACK 後才交控制任務。
        if (ready() && xQueueReceive(incoming,&item,0)==pdTRUE) {
            std::unique_ptr<Message> packet(item);
            if (item->epoch==current.load() && ready()) {
                Incoming in{item->k,item->body.data(),int(item->body.size()),item->retain};
                run(&in);
                return;
            }
        }
        run(nullptr);
    }
};
}
