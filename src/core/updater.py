import os
import sys
import subprocess
import re
import shutil
import tempfile
import time
import hashlib
import zipfile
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


def safe_extract_zip(zip_path: Path, dest: Path) -> None:
    """Extract a zip, rejecting absolute paths and path traversal."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(zip_path) as zf:
        for name in zf.namelist():
            norm = name.replace("\\", "/")
            parts = norm.split("/")
            if norm.startswith("/") or (len(norm) > 1 and norm[1] == ":") or ".." in parts:
                raise ValueError(f"Zip berisi path tidak aman: {name}")
            target = (dest / norm).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise ValueError(f"Zip berisi path di luar tujuan: {name}")
        zf.extractall(dest)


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
        self.expected_sha256 = None
        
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
            self.expected_sha256 = None

            if latest_ver_str and download_url:
                latest_ver = version.parse(latest_ver_str)
                if latest_ver > self.current_version:
                    self.expected_sha256 = data.get("sha256") or None
                    return True, str(latest_ver), download_url
                    
        except Exception:
            pass
            
        return False, str(self.current_version), None

    def _check_local_updates(self):
        """
        Check for updates in local/network directory.
        Returns tuple: (update_available: bool, latest_version: str, file_path: Path)
        """
        self.expected_sha256 = None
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

            if self.expected_sha256:
                h = hashlib.sha256()
                with open(local_path, 'rb') as f:
                    for block in iter(lambda: f.read(1024 * 1024), b''):
                        h.update(block)
                if h.hexdigest().lower() != self.expected_sha256.lower():
                    raise ValueError("Checksum update tidak cocok")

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

    def _get_restart_args(self, base_dir: Path) -> list:
        """Restart target as a list of args (exe [script]); empty if unknown."""
        if getattr(sys, "frozen", False):
            return [sys.executable]
        run_bat = base_dir / "run.bat"
        if run_bat.exists():
            return [str(run_bat)]
        main_py = base_dir / "main.py"
        if main_py.exists():
            return [sys.executable, str(main_py)]
        return []

    def _script_args(self, staging_dir: Path, restart: bool = True) -> list:
        """Arguments for the update script (%~1 staging, %~2 base, %~3 pid, %~4/%~5 restart)."""
        args = [str(staging_dir), str(self.base_dir), str(os.getpid())]
        if restart:
            args += self._get_restart_args(self.base_dir)
        return args

    def create_update_script(self, staging_dir: Path, restart: bool = True) -> Path:
        """
        Writes the (pure ASCII) update batch script outside the staging dir.
        All paths are passed as command-line arguments (see _script_args), so
        non-ASCII characters and '%' in paths are safe.
        """
        script_path = self.temp_dir / "update_installer.bat"
        restart_args = self._get_restart_args(self.base_dir) if restart else []
        log.info(f"Creating update script - Base: {self.base_dir}, Restart: {restart_args}")

        bat_content = """@echo off
title CoreTax Auto Updater
echo ============================================
echo CoreTax Auto - Update Installer
echo ============================================
echo.
echo Menunggu aplikasi ditutup...
timeout /t 2 /nobreak >nul
taskkill /PID %~3 /F /T >nul 2>&1
timeout /t 1 /nobreak >nul

echo.
echo Memperbarui CoreTax Auto...
robocopy "%~1" "%~2" /E /R:5 /W:2 /XD data logs venv /XF settings.yaml /NFL /NDL /NJH /NJS /NP
if errorlevel 8 goto :failed

rmdir /s /q "%~1" >nul 2>&1

echo.
echo ============================================
echo Update selesai!
echo ============================================
timeout /t 2 /nobreak >nul
cd /d "%~2"
"""
        if restart_args:
            bat_content += "echo Menjalankan ulang aplikasi...\n"
            bat_content += 'start "" "%~4"' + (' "%~5"' if len(restart_args) > 1 else "") + "\n"
        bat_content += '(goto) 2>nul & del "%~f0"\n'
        bat_content += """
:failed
echo.
echo Update GAGAL. Silakan ekstrak manual dari folder staging:
echo %~1
pause
exit /b 1
"""
        with open(script_path, "w", encoding="mbcs") as f:
            f.write(bat_content)

        log.info(f"Update script created: {script_path}")
        return script_path

    def _get_restart_command(self, base_dir: Path) -> str:
        """Restart command as a quoted string (informational/logging)."""
        args = self._get_restart_args(base_dir)
        if not args:
            log.warning("No restart command found")
        return " ".join(f'"{a}"' for a in args)

    def perform_update(self, zip_path: Path) -> bool:
        """
        Extracts the update to a staging dir and launches the installer script.
        Returns True if the script was started (caller must then shut down the
        app); False on failure. Never calls sys.exit.
        """
        try:
            staging = self.temp_dir / "staging"
            if staging.exists():
                shutil.rmtree(staging)
            staging.mkdir(parents=True)
            safe_extract_zip(Path(zip_path), staging)

            script_path = self.create_update_script(staging)
            log.info(f"Starting update script: {script_path}")
            subprocess.Popen(
                [str(script_path)] + self._script_args(staging),
                creationflags=subprocess.CREATE_NEW_CONSOLE,
            )
            return True
        except Exception as e:
            log.error(f"Failed to start update: {e}")
            return False
