#pragma once
#include "wire.hpp"
#include <WiFi.h>
#include <esp_sntp.h>
#include <mqtt_client.h>

namespace guava::board {
// 僅編譯核對 SDK 型別。Mock 不啟動 Wi-Fi、SNTP 或 MQTT。
inline bool associated() { return WiFi.status()==WL_CONNECTED; }
inline int64_t syncSeconds(const timeval& t) {
    return t.tv_sec>0 && t.tv_usec>=0 && t.tv_usec<1000000 ? t.tv_sec : 0;
}
// 後續只從 SNTP 同步回呼送入單次時間事件，不把每輪系統時間當成重新校時。
inline void bindSync(sntp_sync_time_cb_t cb) {
    sntp_set_time_sync_notification_cb(cb);
}
inline bool options(esp_mqtt_client_config_t& out,const char* offline,int length) {
    constexpr auto status=route(Kind::Status);
    out={};
    if (!offline || length<=0 || unsigned(length)>status.limit) return false;
    out.protocol_ver=MQTT_PROTOCOL_V_3_1_1;
    out.buffer_size=out.out_buffer_size=bufferBytes;
    out.disable_clean_session=0;
    out.lwt_topic=status.topic;
    out.lwt_msg=offline; // 呼叫者持有已驗證的當次開機離線 status
    out.lwt_msg_len=length;
    out.lwt_qos=status.qos;
    out.lwt_retain=status.retain;
    return true;
}
inline Fragment fragment(uint32_t generation,const esp_mqtt_event_t& e) {
    return {generation,e.msg_id,e.qos,int(e.retain),e.topic,e.topic_len,
            e.current_data_offset,e.total_data_len,e.data,e.data_len};
}
}
