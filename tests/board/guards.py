"""用離線預處理及假的 SCons 目標檢查安全閘，絕不啟動燒錄工具。"""
from pathlib import Path
import runpy
import subprocess
import sys
import types
from unittest.mock import patch


def check():
    folder = Path(".venv/board-pio/packages/toolchain-xtensa-esp32/bin")
    cpp = next(folder.glob("*-g++.exe"))
    result = subprocess.run([str(cpp), "-E", "-x", "c++",
                             "firmware/guava_controller/guava_controller.ino"],
                            capture_output=True)
    if not result.returncode or b"Only the isolated ESP32 mock build is permitted" not in result.stderr:
        raise RuntimeError(result.stderr[:300])
    print("Default .ino guard OK")
    script = types.ModuleType("SCons.Script")
    with patch.dict(sys.modules, {"SCons": types.ModuleType("SCons"), "SCons.Script": script}):
        for goal in ["upload", "uploadfs", "program", "erase", "debug", "buildprog"]:
            script.COMMAND_LINE_TARGETS = [goal]
            try:
                runpy.run_path("firmware/board_mock/no_upload.py")
            except SystemExit:
                if goal == "buildprog":
                    raise
                print("simulated target blocked:", goal)
            else:
                if goal != "buildprog":
                    raise RuntimeError(goal)
    print("Mock SCons guard OK")


if __name__ == "__main__":
    check()
