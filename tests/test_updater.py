import sys
import zipfile

import pytest

from src.core.updater import Updater, safe_extract_zip


def test_safe_extract_rejects_traversal(tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with pytest.raises(ValueError):
        safe_extract_zip(z, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_safe_extract_rejects_absolute(tmp_path):
    z = tmp_path / "abs.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("/abs.txt", "x")
    with pytest.raises(ValueError):
        safe_extract_zip(z, tmp_path / "out")


def test_safe_extract_ok(tmp_path):
    z = tmp_path / "ok.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("sub/a.txt", "hello")
    safe_extract_zip(z, tmp_path / "out")
    assert (tmp_path / "out" / "sub" / "a.txt").read_text() == "hello"


def test_update_script_preserves_user_files(tmp_path):
    s = Updater().create_update_script(tmp_path / "staging").read_text(encoding="mbcs")
    assert "robocopy" in s and "/XD data logs venv" in s and "/XF settings.yaml" in s
    assert "if errorlevel 8" in s and "%errorlevel%" not in s
    assert 'cd /d "' in s
    assert "powershell" not in s.lower() and "tar " not in s


def test_update_script_outside_staging(tmp_path):
    staging = tmp_path / "staging"
    script = Updater().create_update_script(staging)
    assert staging not in script.parents


def test_restart_uses_sys_executable_when_frozen(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Nama Lain.exe"))
    assert '"' + str(tmp_path / "Nama Lain.exe") + '"' in Updater()._get_restart_command(tmp_path)


def test_restart_source_mode_uses_run_bat(monkeypatch, tmp_path):
    monkeypatch.delattr(sys, "frozen", raising=False)
    (tmp_path / "run.bat").write_text("x")
    assert '"' + str(tmp_path / "run.bat") + '"' in Updater()._get_restart_command(tmp_path)


def test_checksum_mismatch_raises(tmp_path):
    src = tmp_path / "app_v9.9.9.zip"
    src.write_bytes(b"data")
    u = Updater()
    u.expected_sha256 = "0" * 64
    with pytest.raises(ValueError, match="Checksum update tidak cocok"):
        u.download_update(src)


def test_checksum_match_ok(tmp_path):
    import hashlib
    src = tmp_path / "app_v9.9.9.zip"
    src.write_bytes(b"data")
    u = Updater()
    u.expected_sha256 = hashlib.sha256(b"data").hexdigest().upper()
    assert u.download_update(src).exists()


def test_process_version_data_reads_sha256():
    u = Updater()
    u._process_version_data({"version": "999.0.0", "url": "https://x/a.zip", "sha256": "ab" * 32})
    assert u.expected_sha256 == "ab" * 32
    u._process_version_data({"version": "999.0.0", "url": "https://x/a.zip"})
    assert u.expected_sha256 is None


def test_perform_update_no_exit_and_stages(monkeypatch, tmp_path):
    import subprocess
    z = tmp_path / "u.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("a.txt", "1")
    u = Updater()
    u.temp_dir = tmp_path / "tmp"
    u.temp_dir.mkdir()
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: calls.append((a, k)))
    assert u.perform_update(z) is True
    assert (u.temp_dir / "staging" / "a.txt").exists()
    assert calls and calls[0][1]["creationflags"] == subprocess.CREATE_NEW_CONSOLE


def test_perform_update_bad_zip_returns_false(tmp_path):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../x", "1")
    u = Updater()
    u.temp_dir = tmp_path / "tmp"
    u.temp_dir.mkdir()
    assert u.perform_update(z) is False
