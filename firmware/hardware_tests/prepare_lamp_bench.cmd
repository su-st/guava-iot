@echo off
setlocal
set "DEST=.venv\A_Lamp_Driver_Bench"
if exist "%DEST%" (
  echo Bench folder exists. Rename or move it first to keep prior tests.
  exit /b 1
)
mkdir "%DEST%"
if errorlevel 1 exit /b 1
copy /Y "firmware\hardware_tests\arduino\A_Lamp_Driver_Bench\A_Lamp_Driver_Bench.ino" "%DEST%\" >nul || exit /b 1
for %%F in (sensor_sampler.hpp sensor_acquisition.hpp esp32_sensor_source.hpp lamp_optical.hpp lamp_driver.hpp esp32_rgb_bench_output.hpp) do (
  copy /Y "firmware\guava_controller\src\drivers\%%F" "%DEST%\" >nul || exit /b 1
)
copy /Y "contracts\v1\hardware.hpp" "%DEST%\" >nul || exit /b 1
echo Prepared %DEST%\A_Lamp_Driver_Bench.ino
exit /b 0
