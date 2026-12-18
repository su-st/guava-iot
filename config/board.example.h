#pragma once
// A 待核定，空值不對應實際腳位
constexpr bool hardware_enabled = false;
constexpr int ambient_pin=-1, lamp_pin=-1, soil_pin=-1, dht_pin=-1;
constexpr int relay_pin=-1, data_pin=-1, sda_pin=-1, scl_pin=-1;
// TODO A 核實觸發極性、ADC 範圍、電流及上電狀態後另交本機設定。
