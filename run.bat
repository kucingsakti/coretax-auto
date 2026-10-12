@echo off
echo ====================================
echo CoreTax Auto - Starting Application
echo ====================================

echo.
echo Checking virtual environment...
if not exist "venv\Scripts\activate.bat" (
    echo ❌ Virtual environment not found!
    echo Please run setup_distribution.bat first
    pause
    exit /b 1
)

echo ✓ Virtual environment found

echo.
echo Activating virtual environment...
call venv\Scripts\activate.bat

echo.
echo Checking Python and dependencies...
python --version
if %errorlevel% neq 0 (
    echo ❌ Python not working in virtual environment
    echo Please run setup_distribution.bat again
    pause
    exit /b 1
)

echo.
echo Starting CoreTax Auto...
echo ====================================
echo.

python main.py

echo.
echo ====================================
echo Application closed
echo ====================================
pause