@echo off
echo ====================================
echo CoreTax Auto - System Check
echo ====================================

echo.
echo 1. Checking Python...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ Python not found
    echo Please install Python 3.8+ from https://python.org
) else (
    python --version
    echo ✓ Python found
)

echo.
echo 2. Checking pip...
pip --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ pip not found
) else (
    pip --version
    echo ✓ pip found
)

echo.
echo 3. Checking Google Chrome...
reg query "HKEY_CURRENT_USER\Software\Google\Chrome\BLBeacon" /v version >nul 2>&1
if %errorlevel% neq 0 (
    echo ⚠️ Chrome version not detected in registry
    echo Please ensure Google Chrome is installed
) else (
    for /f "tokens=3" %%i in ('reg query "HKEY_CURRENT_USER\Software\Google\Chrome\BLBeacon" /v version 2^>nul ^| find "version"') do echo ✓ Chrome found: %%i
)

echo.
echo 4. Checking internet connection...
ping google.com -n 1 >nul 2>&1
if %errorlevel% neq 0 (
    echo ⚠️ Internet connection issue
    echo ChromeDriver auto-download may not work
) else (
    echo ✓ Internet connection OK
)

echo.
echo 5. Checking disk space...
for /f "tokens=3" %%i in ('dir /-c ^| find "bytes free"') do echo Available space: %%i bytes

echo.
echo ====================================
echo System Check Complete
echo ====================================
echo.
echo If all checks passed, you can run:
echo 1. setup_distribution.bat (first time)
echo 2. run_distribution.bat (to start app)
echo.
pause