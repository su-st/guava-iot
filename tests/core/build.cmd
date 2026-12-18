@echo off
setlocal
if not exist .venv exit /b 2
if not defined VSCMD_VER (
  for /f "usebackq tokens=*" %%i in (`"%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do call "%%i\VC\Auxiliary\Build\vcvars64.bat"
)
cl /nologo /std:c++17 /EHsc /utf-8 /W4 /Icontracts\v1 /Ifirmware\guava_controller\src\core /Ifirmware\guava_controller\src\drivers tests\replay\runner.cpp /Fo.venv\runner.obj /Fe.venv\runner.exe
