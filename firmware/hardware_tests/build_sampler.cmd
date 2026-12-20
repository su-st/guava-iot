@echo off
setlocal
rem Run from project root. No GPIO, network or flashing.
if not exist .venv mkdir .venv
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%i\VC\Auxiliary\Build\vcvars64.bat"
)
cl /nologo /std:c++17 /EHsc /utf-8 /W4 /Icontracts\v1 /Ifirmware\guava_controller\src\drivers firmware\hardware_tests\test_sensor_sampler.cpp /Fo.venv\sensor_sampler.obj /Fe.venv\sensor_sampler.exe
if errorlevel 1 exit /b 1
.venv\sensor_sampler.exe
exit /b %errorlevel%
