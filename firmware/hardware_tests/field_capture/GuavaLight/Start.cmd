@echo off
setlocal
pushd "%~dp0"
py -3 -c "import sys;sys.exit(sys.version_info<(3,8))" >nul 2>&1
if not errorlevel 1 (
    py -3 -B record.py
) else (
    python -B record.py
)
echo.
pause
popd
