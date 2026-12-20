@echo off
setlocal
set "DEST=.venv\A_Hardware_Bench"
if exist "%DEST%" (
  echo Bench folder exists. Rename or move it first to keep prior tests.
  exit /b 1
)
mkdir "%DEST%\src\drivers"
if errorlevel 1 exit /b 1
mkdir "%DEST%\src\display"
if errorlevel 1 exit /b 1
copy /Y "firmware\hardware_tests\arduino\A_Hardware_Bench\A_Hardware_Bench.ino" "%DEST%\" >nul || exit /b 1
for %%F in (sensor_sampler.hpp sensor_acquisition.hpp esp32_sensor_source.hpp lamp_optical.hpp lamp_driver.hpp esp32_rgb_bench_output.hpp hardware_adapter.hpp) do (
  copy /Y "firmware\guava_controller\src\drivers\%%F" "%DEST%\src\drivers\" >nul || exit /b 1
)
for %%F in (oled_view.hpp esp32_oled_output.hpp) do (
  copy /Y "firmware\guava_controller\src\display\%%F" "%DEST%\src\display\" >nul || exit /b 1
)
rem One contract file, two forwarding headers for nested includes.
copy /Y "contracts\v1\hardware.hpp" "%DEST%\src\" >nul || exit /b 1
> "%DEST%\src\drivers\hardware.hpp" echo #include "../hardware.hpp"
> "%DEST%\src\display\hardware.hpp" echo #include "../hardware.hpp"
echo Prepared %DEST%\A_Hardware_Bench.ino
exit /b 0
