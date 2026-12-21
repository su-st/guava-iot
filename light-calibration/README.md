# B 光照分析

輸入 data/simulated/light.csv，空 reference_lux 禁止擬合。TODO B 依 session_id 分組，輸出模型版本、係數、參考設備、有效範圍、獨立 MAE／RMSE 與門檻一致率。通過 T17、T18 才交 D。雙 LDR 映射另記關燈樣本及誤差，不能以亮燈期間資料補值。
## 光照分析工具

分析程式：sunset/light_analysis.py

實機方向為 BRIGHTER_LOW，越亮 ADC 越低。
保留原始 ADC，不再次反轉數值。

執行既有 CSV 統計：

python -m sunset.light_analysis --input data/simulated/light.csv --output .venv/light_analysis.json

有可信參考設備時，另指定感測器、參考設備、
訓練場次及完全獨立的驗證場次。

模型比較：

- 線性模型：lux = intercept + slope × ADC
- 非線性模型：lux = exp(intercept + slope × ADC) - 1
- 輸出 MAE、RMSE、有效 ADC 範圍及資料數量。
- 不對超出有效範圍的資料進行驗證。
- 未提供可信參考設備時，不擬合 lux 模型。

原始實測須先核對健康狀態、時間有效性、
燈具干擾及量測條件，再整理為分析 CSV。

目前僅完成程式及合成測試，
正式模型驗證、門檻一致率及雙 LDR 映射仍待實測。