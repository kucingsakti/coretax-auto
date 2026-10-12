# Python Version Compatibility Fix

## Problem
You're getting compilation errors when installing pandas because **Python 3.14 is too new** and many packages don't support it yet.

## Error Message
```
error C2198: 'int _PyLong_AsByteArray(...)': too few arguments for call
```

This happens because pandas 2.1.4 doesn't support Python 3.14's API changes.

---

## **SOLUTION: Install Python 3.12 (Recommended)**

### Step 1: Uninstall Python 3.14

**Windows 11/10:**
1. Press `Windows + I` to open Settings
2. Go to **Apps** → **Installed apps**
3. Search for "Python 3.14"
4. Click the three dots `...` → **Uninstall**

**Or via Control Panel:**
1. Open Control Panel
2. Programs → Programs and Features
3. Find "Python 3.14" → Right-click → Uninstall

### Step 2: Download Python 3.12

1. Visit: **https://www.python.org/downloads/**
2. Click **Download Python 3.12.x** (latest 3.12 version)
3. Run the installer

### Step 3: Install Python 3.12

**IMPORTANT SETTINGS:**
- ✅ **Check "Add Python 3.12 to PATH"** (MUST DO!)
- ✅ Check "Install for all users" (optional)
- Click **Install Now**

### Step 4: Verify Installation

Open **new** Command Prompt (close old ones):
```cmd
python --version
```

Should show: `Python 3.12.x`

### Step 5: Run Setup Again

```cmd
cd path\to\coretax-auto
setup.bat
```

---

## Alternative: Try Python 3.13+ (Experimental)

If you want to keep Python 3.14, try running setup again:

```cmd
setup.bat
```

The new setup script will:
1. Detect Python 3.14
2. Warn you about compatibility
3. Try to install newer package versions
4. May or may not work (experimental)

---

## Manual Installation (If setup.bat fails)

```cmd
# 1. Delete old venv if exists
rmdir /s /q venv

# 2. Create new virtual environment
python -m venv venv

# 3. Activate
venv\Scripts\activate

# 4. Upgrade pip
python -m pip install --upgrade pip

# 5. Try installing one by one
pip install playwright==1.48.0
pip install customtkinter==5.2.2
pip install requests==2.32.3
pip install pyyaml==6.0.2
pip install loguru==0.7.2
pip install openpyxl==3.1.5

# 6. Try pandas (may fail on Python 3.14)
pip install pandas

# 7. If pandas fails, use Python 3.12 instead!

# 8. Install Playwright browsers
playwright install chromium
```

---

## Check Which Python Versions You Have

```cmd
# Check default Python
python --version

# Check all Python installations
where python

# Check Python 3.12 specifically (if installed)
py -3.12 --version

# Use specific Python version
py -3.12 -m venv venv
```

---

## Why Python 3.12 Instead of 3.14?

| Version | Status | Compatibility |
|---------|--------|---------------|
| Python 3.14 | 🔴 Pre-release | Many packages broken |
| Python 3.13 | 🟡 New (Oct 2024) | Some packages work |
| **Python 3.12** | ✅ **Stable** | **All packages work** |
| Python 3.11 | ✅ Stable | All packages work |
| Python 3.10 | ✅ Stable | All packages work |

**Recommendation: Use Python 3.12** - It's the latest stable version with full package support.

---

## Still Having Issues?

### Check if Python is in PATH:
```cmd
echo %PATH%
```
Should contain something like: `C:\Users\...\Python312\`

### Reinstall with PATH:
If Python installed but not in PATH:
1. Run Python installer again
2. Choose **Modify**
3. Click **Next**
4. Check **Add Python to environment variables**
5. Click **Install**

### Use Python Launcher:
```cmd
# Instead of 'python', use 'py'
py --version
py -3.12 --version

# Create venv with specific version
py -3.12 -m venv venv
```

---

## Quick Fix Summary

```cmd
# The fastest fix:
1. Uninstall Python 3.14
2. Install Python 3.12 from python.org
3. Check "Add to PATH" during install
4. Open NEW Command Prompt
5. Run: python --version  (should show 3.12.x)
6. Run: setup.bat
7. Done!
```

---

## Need Help?

- Python 3.12 Download: https://www.python.org/downloads/
- Setup Issues: Check logs in console output
- Still stuck? Open an issue with your error message

Good luck!
