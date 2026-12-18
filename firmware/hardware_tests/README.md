# A 的實板測試入口

目前只允許 tests/replay/runner.cpp 假驅動。TODO A 接受核定 board 設定，交付 SampleFrame、電氣量測、讀值方向及光學回饋記錄，依 T01、08、09、19、20、21 驗收。任何樣本缺失先標 Missing。OLED 實作放 src/display，驅動放 src/drivers。
