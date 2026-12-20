#pragma once
#include "../core/control.hpp"
#include <array>
#ifdef ARDUINO_ARCH_ESP32
#include <nvs.h>
#endif

namespace guava::board {
// 固定欄位、版本、場域識別與校驗。只保存安全紀錄，不持久化 ON 或可重播的命令。
using Image=std::array<uint64_t,7>;
inline uint64_t checkImage(const Image& image) {
    uint64_t sum=14695981039346656037ull;
    for (unsigned i=0;i<6;++i) {
        for (int shift=0;shift<64;shift+=8) {
            sum^=(image[i]>>shift)&255u;
            sum*=1099511628211ull;
        }
    }
    return sum;
}
inline bool unpack(const Image& image,uint64_t profile,GuardRecord& out) {
    if (!profile || image[0]!=0x475541560001ull || image[1]!=profile ||
        image[2]>50000 || image[3]>4102444800ull || image[4]>4102444800ull ||
        image[5]>7 || image[6]!=checkImage(image)) return false;
    const auto day=int64_t(image[2])-1;
    const auto stop=int64_t(image[3]);
    const auto start=day*86400-28800;
    if (day<0 ? (stop || (image[5]&1)) : (stop<=start || stop>=start+172800)) return false;
    out={day,stop,int64_t(image[4]),bool(image[5]&1),bool(image[5]&2),bool(image[5]&4)};
    return true;
}
template<class Backend>
class GuardSlot final : public GuardStore {
    Backend& io;
    uint64_t profile;
public:
    GuardSlot(Backend& b,uint64_t id):io(b),profile(id) {}
    bool loadGuard(GuardRecord& out) override {
        Image image{};
        return io.readImage(image) && unpack(image,profile,out);
    }
    bool saveGuard(const GuardRecord& record) override {
        if (record.night_day< -1 || record.night_day>=50000) return false;
        Image image{0x475541560001ull,profile,uint64_t(record.night_day+1),uint64_t(record.hard_stop),
                    uint64_t(record.off_until),unsigned(record.closed+2*record.locked+4*record.ambient_failed),0};
        image[6]=checkImage(image);
        GuardRecord check{};
        return unpack(image,profile,check) && io.writeImage(image) && loadGuard(check) && check==record;
    }
};
#ifdef ARDUINO_ARCH_ESP32
// 未授權初始化時不建立空白保護。無資料、版本錯誤或讀寫失敗交由 Monitor 鎖定。
class NvsBackend {
    const char* space;
public:
    explicit NvsBackend(const char* name="guava-guard"):space(name) {}
    bool readImage(Image& image) {
        nvs_handle_t handle{};
        if (nvs_open(space,NVS_READONLY,&handle)!=ESP_OK) return false;
        size_t bytes=sizeof image;
        auto result=nvs_get_blob(handle,"guard-v1",image.data(),&bytes);
        nvs_close(handle);
        return result==ESP_OK && bytes==sizeof image;
    }
    bool writeImage(const Image& image) {
        nvs_handle_t handle{};
        if (nvs_open(space,NVS_READWRITE,&handle)!=ESP_OK) return false;
        bool ok=nvs_set_blob(handle,"guard-v1",image.data(),sizeof image)==ESP_OK &&
                nvs_commit(handle)==ESP_OK;
        nvs_close(handle);
        return ok;
    }
};
using NvsGuard=GuardSlot<NvsBackend>;
#endif
}
