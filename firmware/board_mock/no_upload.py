"""此專案只允許建置，不產生或執行上傳作業。"""
from SCons.Script import COMMAND_LINE_TARGETS

if set(COMMAND_LINE_TARGETS) - {"clean", "buildprog", "size", "checkprogsize"}:
    raise SystemExit("GUAVA_MOCK_ONLY: build targets only")
