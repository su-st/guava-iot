#pragma once
// 僅限桌面測試。不可加入 Arduino 編譯搜尋路徑。
#include <map>
#include <vector>
#include <string>
#include <cstring>
using nvs_handle_t=unsigned;
constexpr int ESP_OK=0,NVS_READONLY=0,NVS_READWRITE=1;
inline std::map<std::string,std::vector<unsigned char>> persisted;
inline std::vector<unsigned char> pending;
inline std::string spaceName;
constexpr int ESP_ERR_NVS_NOT_FOUND=1;
inline bool failOpen=false;
inline bool failCommit=false;
inline int nvs_open(const char* name,int mode,nvs_handle_t* h) {
    if(failOpen) return 2;
    spaceName=name; *h=1;
    if(mode==NVS_READWRITE) persisted.try_emplace(name);
    return mode==NVS_READONLY && !persisted.count(name)?1:0;
}
inline void nvs_close(nvs_handle_t){pending.clear();}
inline int nvs_get_blob(nvs_handle_t,const char*,void* dest,size_t* n) {
    auto& stored=persisted.at(spaceName);
    if (stored.empty()) return ESP_ERR_NVS_NOT_FOUND;
    if (*n<stored.size()) return 1;
    *n=stored.size();
    std::memcpy(dest,stored.data(),*n);
    return 0;
}
inline int nvs_set_blob(nvs_handle_t,const char*,const void* data,size_t n) {
    auto p=static_cast<const unsigned char*>(data);
    pending.assign(p,p+n);
    return 0;
}
inline int nvs_commit(nvs_handle_t) {
    if (failCommit) return 1;
    persisted[spaceName]=pending;
    return 0;
}
