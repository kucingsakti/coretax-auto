@echo off
echo ====================================
echo CoreTax Auto - Setup Distribution
echo ====================================

echo.
echo Checking Python installation...
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ Python not found!
    echo Please install Python 3.11 or 3.12 from https://python.org
    echo Make sure to check "Add Python to PATH" during installation
    pause
    exit /b 1
)

python --version
echo ✓ Python found

echo.
echo Checking pip...
pip --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ❌ pip not found!
    echo Please reinstall Python with pip included
    pause
    exit /b 1
)

echo ✓ pip found

echo.
echo Creating virtual environment...
if exist "venv" (
    echo Virtual environment already exists, removing old one...
    rmdir /S /Q venv
)

python -m venv venv
if %errorlevel% neq 0 (
    echo ❌ Failed to create virtual environment
    pause
    exit /b 1
)

echo ✓ Virtual environment created

echo.
echo Activating virtual environment...
call venv\Scripts\activate.bat
if %errorlevel% neq 0 (
    echo ❌ Failed to activate virtual environment
    pause
    exit /b 1
)

echo ✓ Virtual environment activated

echo.
echo Installing dependencies...
pip install --upgrade pip
pip install -r requirements.txt
if %errorlevel% neq 0 (
    echo ❌ Failed to install dependencies
    echo Check your internet connection and try again
    pause
    exit /b 1
)

echo ✓ Dependencies installed successfully

echo.
echo Creating data directories...
if not exist "data" mkdir data
if not exist "data\json" mkdir data\json
if not exist "data\xlsx" mkdir data\xlsx
if not exist "data\pdf" mkdir data\pdf
if not exist "logs" mkdir logs

echo ✓ Directories created

echo.
echo Checking configuration...
if not exist "config\settings.yaml" (
    if exist "config\settings.yaml.example" (
        echo Copying example configuration...
        copy "config\settings.yaml.example" "config\settings.yaml"
        echo ✓ Configuration file created from example
    ) else (
        echo ⚠️ No configuration file found
        echo You may need to create config\settings.yaml manually
    )
) else (
    echo ✓ Configuration file exists
)

echo.
echo ====================================
echo SETUP COMPLETED SUCCESSFULLY!
echo ====================================
echo.
echo To run the application:
echo 1. Double-click run.bat
echo 2. Or run: run.bat
echo.
echo The application will start automatically.
echo ====================================
pause