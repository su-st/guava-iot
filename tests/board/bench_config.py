"""從已審閱的隔離 A 快照建立唯讀採集測試編譯設定，不啟用硬體。"""
from pathlib import Path
import sys
import re
root = Path(sys.argv[1]).resolve().relative_to(Path(".venv").resolve())
drivers = (Path(".venv") / root / "firmware/guava_controller/src/drivers").as_posix()
if not re.fullmatch(r"[A-Za-z0-9._/-]+",drivers) or not Path(drivers,"esp32_sensor_source.hpp").is_file():
    raise ValueError("請使用 .venv 下已審查的 A 版本")
cfg = Path("firmware/board.ini").read_text(encoding="utf-8")
cfg = cfg.replace("esp32_mock","a_d_bench").replace("esp32dev","nodemcu-32s")
cfg = cfg.replace("build_flags =",f"build_flags =\n    -DGUAVA_A_BENCH=1\n    -I{drivers}")
Path(".venv/a_d.ini").write_text(cfg,encoding="utf-8")
