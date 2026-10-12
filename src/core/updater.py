import os
import sys
import subprocess
import re
import shutil
import tempfile
import time
import requests
from pathlib import Path
from packaging import version
from src import __version__
from src.utils.logger import log


def _is_frozen():
    """Check if running as PyInstaller frozen executable"""
    return getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS')


def _get_executable_path():
    """Get the path to the current executable or script"""
    if _is_frozen():
        return Path(sys.executable)
    else:
        return Path(__file__).parent.parent.parent / "main.py"


def _get_base_dir():
    """Get the base directory of the application"""
    if _is_frozen():
        return Path(sys.executable).parent
    else:
        return Path(__file__).parent.parent.parent


class Updater:
    """Handles application updates for both development and frozen executable environments"""

    # GitHub repository info for online updates
    GITHUB_REPO = "user/coretax-auto"  # Change this to your actual repo
    GITHUB_API_URL = "https://api.github.com/repos/{repo}/releases/latest"

    def __init__(self, update_dir: str = None):
        """
        Initialize updater.
        
        Args:
            update_dir: Local/network directory to check for updates.
                       If None, will only check GitHub releases.
        """
        self.update_dir = Path(update_dir) if update_dir else None
        self.current_version = version.parse(__version__)
        self.temp_dir = Path(tempfile.gettempdir()) / "coretax_auto_update"
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.is_frozen = _is_frozen()
        self.base_dir = _get_base_dir()
        
        log.info(f"Updater initialized - Frozen: {self.is_frozen}, Base: {self.base_dir}")

    def check_for_updates(self):
        """
        Checks for updates in the update directory, R2, or from GitHub releases.
        Returns tuple: (update_available: bool, latest_version: str, file_path_or_url: Path|str)
        """
        from src.core.config import Config
        config = Config()
        
        mode = config.get("update.mode", "r2")
        
        if mode == "r2":
            result = self._check_r2_updates(config)
            if result[0]:
                return result
                
        # Fallback to local/network directory if manual mode or r2 failed/not configured
        if self.update_dir:
            result = self._check_local_updates()
            if result[0]:
                return result

        return False, str(self.current_version), None

    def _check_r2_updates(self, config):
        """
        Check for updates in Cloudflare R2 bucket via latest.json
        """
        try:
            r2_config = config.get("update.r2", {})
            public_domain = r2_config.get("public_custom_domain")
            
            # 1. Try public domain first (fastest, no auth needed)
            if public_domain:
                url = f"{public_domain.rstrip('/')}/latest.json"
                try:
                    response = requests.get(url, timeout=10)
                    if response.status_code == 200:
                        data = response.json()
                        return self._process_version_data(data)
                except Exception as e:
                    log.warning(f"Failed to check R2 public domain: {e}")

            # 2. Try authenticated R2 check if configured
            endpoint = r2_config.get("endpoint_url")
            access_key = r2_config.get("access_key")
            secret_key = r2_config.get("secret_key")
            bucket = r2_config.get("bucket_name")

            if endpoint and access_key and secret_key and bucket:
                try:
                    import boto3
                    from botocore.config import Config as BotoConfig
                    
                    s3 = boto3.client(
                        's3',
                        endpoint_url=endpoint,
                        aws_access_key_id=access_key,
                        aws_secret_access_key=secret_key,
                        config=BotoConfig(signature_version='s3v4')
                    )
                    
                    # Download latest.json to memory
                    response = s3.get_object(Bucket=bucket, Key='coretax-auto/latest.json')
                    content = response['Body'].read().decode('utf-8')
                    import json
                    data = json.loads(content)
                    
                    return self._process_version_data(data)
                    
                except ImportError:
                    log.error("boto3 not installed, cannot check R2 authenticated")
                except Exception as e:
                    log.error(f"R2 authenticated check failed: {e}")

            return False, str(self.current_version), None
            
        except Exception as e:
            log.error(f"Error checking R2 updates: {e}")
            return False, str(self.current_version), None

    def _process_version_data(self, data):
        """Helper to process version json data"""
        try:
            latest_ver_str = data.get("version")
            download_url = data.get("url")
            
            if latest_ver_str and download_url:
                latest_ver = version.parse(latest_ver_str)
                if latest_ver > self.current_version:
                    return True, str(latest_ver), download_url
                    
        except Exception:
            pass
            
        return False, str(self.current_version), None

    def _check_local_updates(self):
        """
        Check for updates in local/network directory.
        Returns tuple: (update_available: bool, latest_version: str, file_path: Path)
        """
        try:
            if not self.update_dir or not self.update_dir.exists():
                log.warning(f"Update directory not found: {self.update_dir}")
                return False, str(self.current_version), None

            # Look for zip files with version numbers
            # Matches: ...v1.0.0.zip or ..._1.0.0.zip
            pattern = re.compile(r'[v_](\d+\.\d+\.\d+)\.zip$')

            latest_ver = self.current_version
            latest_file = None
            found_update = False

            # Use iglob for potentially better performance with many files,
            # though usually there aren't many release zips
            for file_path in self.update_dir.glob("*.zip"):
                match = pattern.search(file_path.name)
                if match:
                    ver_str = match.group(1)
                    try:
                        ver = version.parse(ver_str)
                        if ver > latest_ver:
                            latest_ver = ver
                            latest_file = file_path
                            found_update = True
                    except version.InvalidVersion:
                        continue

            return found_update, str(latest_ver), latest_file

        except Exception as e:
            log.error(f"Error checking for updates: {e}")
            # Re-raise or return error state? Returning False is safer for now
            return False, str(self.current_version), None

    def download_update(self, source_path_or_url, progress_callback=None) -> Path:
        """
        Downloads the update file to a local temporary directory.

        Args:
            source_path_or_url: Path to local zip or URL string
            progress_callback: Optional callback(current_bytes, total_bytes)

        Returns:
            Path to the local temporary file
        """
        local_path = None
        try:
            # Check if source is a URL (string starting with http)
            is_url = isinstance(source_path_or_url, str) and source_path_or_url.startswith(('http://', 'https://'))
            
            if is_url:
                url = source_path_or_url
                filename = url.split('/')[-1]
                local_path = self.temp_dir / filename
                
                log.info(f"Starting download from URL {url} to {local_path}")
                
                response = requests.get(url, stream=True, timeout=60)
                response.raise_for_status()
                
                file_size = int(response.headers.get('content-length', 0))
                
                with open(local_path, 'wb') as f:
                    copied = 0
                    chunk_size = 1024 * 1024
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        if chunk:
                            f.write(chunk)
                            copied += len(chunk)
                            if progress_callback and file_size > 0:
                                progress_callback(copied, file_size)
                                
            else:
                # Assume Path object or local path string
                source_path = Path(source_path_or_url)
                if not source_path.exists():
                    raise FileNotFoundError(f"Source file not found: {source_path}")

                local_path = self.temp_dir / source_path.name
                file_size = source_path.stat().st_size

                log.info(f"Starting copy from {source_path} to {local_path} ({file_size} bytes)")

                with open(source_path, 'rb') as fsrc, open(local_path, 'wb') as fdst:
                    copied = 0
                    chunk_size = 1024 * 1024  # 1MB chunks

                    while True:
                        chunk = fsrc.read(chunk_size)
                        if not chunk:
                            break
                        fdst.write(chunk)
                        copied += len(chunk)

                        if progress_callback:
                            progress_callback(copied, file_size)

            log.info("Download completed successfully")
            return local_path

        except Exception as e:
            log.error(f"Failed to download update: {e}")
            if local_path and local_path.exists():
                try:
                    os.remove(local_path)
                except:
                    pass
            raise

    def create_update_script(self, zip_path: Path, restart=True):
        """
        Creates a temporary batch script to perform the update.
        Supports both development environment and frozen executable.
        """
        base_dir = self.base_dir
        script_path = base_dir / "update_installer.bat"
        pid = os.getpid()

        # Determine the executable name for restart
        restart_cmd = self._get_restart_command(base_dir)

        log.info(f"Creating update script - Base: {base_dir}, Restart: {restart_cmd}")

        # Batch script to:
        # 1. Wait/Kill current process
        # 2. Extract zip to base_dir
        # 3. Restart application

        bat_content = f"""@echo off
title CoreTax Auto Updater
echo ============================================
echo CoreTax Auto - Update Installer
echo ============================================
echo.
echo Waiting for application to close...
timeout /t 2 /nobreak >nul
taskkill /PID {pid} /F >nul 2>&1

echo.
echo Updating CoreTax Auto...
echo Source: "{zip_path}"
echo Destination: "{base_dir}"
echo.

REM Try PowerShell first (Windows 10+)
powershell -Command "Expand-Archive -Path '{zip_path}' -DestinationPath '{base_dir}' -Force" 2>nul

if %errorlevel% neq 0 (
    echo PowerShell extraction failed, trying alternative method...
    REM Fallback to tar (Windows 10 1803+)
    tar -xf "{zip_path}" -C "{base_dir}" 2>nul
    if %errorlevel% neq 0 (
        echo.
        echo Update Failed! Please extract manually.
        echo File: {zip_path}
        pause
        exit /b %errorlevel%
    )
)

echo.
echo ============================================
echo Update Complete!
echo ============================================
timeout /t 2 /nobreak >nul
"""
        if restart and restart_cmd:
            bat_content += f'\necho Restarting application...\n'
            bat_content += f'start "" {restart_cmd}\n'

        # Self-delete the batch file
        bat_content += "\n(goto) 2>nul & del \"%~f0\""

        with open(script_path, "w") as f:
            f.write(bat_content)

        log.info(f"Update script created: {script_path}")
        return script_path

    def _get_restart_command(self, base_dir: Path) -> str:
        """
        Determine the correct command to restart the application.
        Checks for various executable names in order of priority.
        """
        # Priority order for executables
        exe_candidates = [
            "CoreTaxAuto.exe",  # Main built executable
            "CoreTaxAuto_Distribution_BAT.exe",
            "main.exe",
        ]

        # Check for exe files first (frozen environment)
        for exe_name in exe_candidates:
            exe_path = base_dir / exe_name
            if exe_path.exists():
                log.info(f"Found executable for restart: {exe_path}")
                return f'"{exe_path}"'

        # Check for run.bat
        run_bat = base_dir / "run.bat"
        if run_bat.exists():
            log.info(f"Found run.bat for restart: {run_bat}")
            return f'"{run_bat}"'

        # Fallback for development environment
        main_py = base_dir / "main.py"
        if main_py.exists():
            python_exe = sys.executable
            log.info(f"Using Python for restart: {python_exe} {main_py}")
            return f'"{python_exe}" "{main_py}"'

        log.warning("No restart command found")
        return ""

    def perform_update(self, zip_path: Path):
        """
        Executes the update process
        """
        try:
            # zip_path should be the local path now
            script_path = self.create_update_script(zip_path)
            log.info(f"Starting update script: {script_path}")

            # Launch the batch script detached
            subprocess.Popen(
                [str(script_path)],
                shell=True,
                creationflags=subprocess.CREATE_NEW_CONSOLE
            )

            # Exit this application
            sys.exit(0)
        except Exception as e:
            log.error(f"Failed to start update: {e}")
            raise
