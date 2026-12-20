@echo off
setlocal
rem Run from project root. Stage the exact tracked code into an ignored IDE sketch folder.
set "DEST=.venv\A_Acquisition_Bench"
if exist "%DEST%" (
  echo Bench folder already exists. Do not overwrite edited sketches. Rename or move it first if preparing a new copy.
  exit /b 1
)
mkdir "%DEST%"
if errorlevel 1 exit /b 1
copy /Y "firmware\hardware_tests\arduino\A_Acquisition_Bench\A_Acquisition_Bench.ino" "%DEST%\" >nul || exit /b 1
copy /Y "firmware\guava_controller\src\drivers\esp32_sensor_source.hpp" "%DEST%\" >nul || exit /b 1
copy /Y "firmware\guava_controller\src\drivers\sensor_acquisition.hpp" "%DEST%\" >nul || exit /b 1
copy /Y "firmware\guava_controller\src\drivers\sensor_sampler.hpp" "%DEST%\" >nul || exit /b 1
copy /Y "contracts\v1\hardware.hpp" "%DEST%\" >nul || exit /b 1
echo Prepared %DEST%\A_Acquisition_Bench.ino
echo Open that sketch in Arduino IDE. Do not build the formal controller.
exit /b 0
