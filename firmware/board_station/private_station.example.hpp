#pragma once
// 僅供 D 在版本庫外準備 private_station.hpp。預設無設定、無網路、無輸出。
// 經核准的私人建置才定義 GUAVA_LOCAL_STATION 並加入私人 include 目錄。
inline const Station* localStation() {
    static Station cfg{};
    // 第六批唯讀站使用 tools/station_read.py 產生含 expectedDevice 的私有設定。
    // lab.ssid/pass/ntp/broker/clientId/user/password 由本機保管，禁止把帳密放進 URI。
    // lab.identity.hostBoot、ttl、lease、approvedConfig 由 C/D 核對。deviceBoot 由主程式產生。
    // lab.clock、night、policy、feedback、profile 由 D 核准。變更安全配置須另編 profile。
    // sensors、timing、soil、optics 交 A 核對，inputsVerified、oledVerified 預設關閉。
    // station_read 不開 rgbOffVerified。未核准不得回傳有效站台。
    return cfg.inputsVerified && cfg.profile ? &cfg : nullptr;
}
