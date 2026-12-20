@echo off
setlocal
rem Project root. Desktop-only; never initializes Arduino hardware.
if not exist .venv mkdir .venv
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%i\VC\Auxiliary\Build\vcvars64.bat"
)
cl /nologo /std:c++17 /EHsc /utf-8 /W4 /Icontracts\v1 /Ifirmware\guava_controller\src\drivers firmware\hardware_tests\test_sensor_acquisition.cpp /Fo.venv\sensor_acquisition.obj /Fe.venv\sensor_acquisition.exe
if errorlevel 1 exit /b 1
.venv\sensor_acquisition.exe
if errorlevel 1 exit /b 1
cl /nologo /std:c++17 /EHsc /utf-8 /W4 /Ifirmware\hardware_tests\arduino_stubs /Icontracts\v1 /Ifirmware\guava_controller\src\drivers firmware\hardware_tests\test_esp32_sensor_source.cpp /Fo.venv\esp32_sensor_source.obj /Fe.venv\esp32_sensor_source.exe
if errorlevel 1 exit /b 1
.venv\esp32_sensor_source.exe
exit /b %errorlevel%
