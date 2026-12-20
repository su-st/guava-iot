@echo off
setlocal
rem Project root; desktop only.
if not exist .venv mkdir .venv
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%i\VC\Auxiliary\Build\vcvars64.bat"
)
cl /nologo /std:c++17 /EHsc /utf-8 /W4 /Icontracts\v1 /Ifirmware\guava_controller\src\drivers firmware\hardware_tests\test_lamp_driver.cpp /Fo.venv\lamp_driver.obj /Fe.venv\lamp_driver.exe
if errorlevel 1 exit /b 1
.venv\lamp_driver.exe
if errorlevel 1 exit /b 1
cl /nologo /std:c++17 /EHsc /utf-8 /W4 /Ifirmware\hardware_tests\lamp_stubs /Icontracts\v1 /Ifirmware\guava_controller\src\drivers firmware\hardware_tests\test_rgb_bench_output.cpp /Fo.venv\rgb_bench_output.obj /Fe.venv\rgb_bench_output.exe
if errorlevel 1 exit /b 1
.venv\rgb_bench_output.exe
exit /b %errorlevel%
