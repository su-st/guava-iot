@echo off
setlocal
if not exist .venv mkdir .venv
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%i\VC\Auxiliary\Build\vcvars64.bat"
)
cl /nologo /std:c++17 /EHsc /utf-8 /W4 /Icontracts\v1 /Ifirmware\guava_controller\src\drivers /Ifirmware\guava_controller\src\display firmware\hardware_tests\test_hardware_adapter.cpp /Fo.venv\hardware_adapter.obj /Fe.venv\hardware_adapter.exe
if errorlevel 1 exit /b 1
.venv\hardware_adapter.exe
if errorlevel 1 exit /b 1
cl /nologo /std:c++17 /EHsc /utf-8 /W4 /Ifirmware\hardware_tests\oled_stubs /Icontracts\v1 /Ifirmware\guava_controller\src\display firmware\hardware_tests\test_esp32_oled_output.cpp /Fo.venv\esp32_oled_output.obj /Fe.venv\esp32_oled_output.exe
if errorlevel 1 exit /b 1
.venv\esp32_oled_output.exe
exit /b %errorlevel%
