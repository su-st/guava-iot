# 資料分區

simulated 為合成輸入，output 是可重建的模擬 SQLite 與 CSV。measured/<site>/<date> 僅存原始實測，replay/<run_id> 存唯讀副本衍生結果、雜湊與遮蔽條件，analysis 與 backups 私存。不得共用 DB、Broker 權限或通知接收器。正式、重播儲存器尚未啟用。
