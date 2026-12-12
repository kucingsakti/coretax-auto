import os
import sys
import zipfile

import pytest

from src.core.updater import Updater, safe_extract_zip


def _updater(tmp_path):
    u = Updater()
    u.temp_dir = tmp_path / "tmp"
    u.temp_dir.mkdir(exist_ok=True)
    return u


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
    s = _updater(tmp_path).create_update_script(tmp_path / "staging").read_text(encoding="mbcs")
    assert "robocopy" in s and "/XD data logs venv" in s and "/XF settings.yaml" in s
    assert "if errorlevel 8" in s and "%errorlevel%" not in s
    assert 'cd /d "' in s
    assert "powershell" not in s.lower() and "tar " not in s


def test_update_script_outside_staging(tmp_path):
    staging = tmp_path / "staging"
    script = _updater(tmp_path).create_update_script(staging)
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
    u = _updater(tmp_path)
    u.expected_sha256 = "0" * 64
    with pytest.raises(ValueError, match="Checksum update tidak cocok"):
        u.download_update(src)


def test_checksum_match_ok(tmp_path):
    import hashlib
    src = tmp_path / "app_v9.9.9.zip"
    src.write_bytes(b"data")
    u = _updater(tmp_path)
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
    u = _updater(tmp_path)
    calls = []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: calls.append((a, k)))
    assert u.perform_update(z) is True
    assert (u.temp_dir / "staging" / "a.txt").exists()
    assert calls and calls[0][1]["creationflags"] == subprocess.CREATE_NEW_CONSOLE


def test_perform_update_bad_zip_returns_false(tmp_path):
    z = tmp_path / "bad.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../x", "1")
    u = _updater(tmp_path)
    assert u.perform_update(z) is False


def test_update_script_robocopy_bounded_and_ascii(tmp_path):
    p = _updater(tmp_path).create_update_script(tmp_path / "staging")
    p.read_bytes().decode("ascii")
    assert "/R:5 /W:2" in p.read_text(encoding="mbcs")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows batch")
def test_update_script_runs_with_non_ascii_paths(tmp_path):
    import subprocess
    base = tmp_path / "José ñ install"
    (base / "config").mkdir(parents=True)
    (base / "data").mkdir()
    (base / "config" / "settings.yaml").write_text("user: mine")
    (base / "data" / "d.txt").write_text("userdata")
    (base / "app.txt").write_text("old")
    z = tmp_path / "u.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("app.txt", "new")
        zf.writestr("config/settings.yaml", "shipped")
        zf.writestr("data/d.txt", "shipped")
    u = _updater(tmp_path)
    u.base_dir = base
    staging = u.temp_dir / "staging José"
    safe_extract_zip(z, staging)
    # In a real update the staged files are extracted long after the installed
    # ones were written, so robocopy sees them as "Newer". Here both are written
    # within the same millisecond; robocopy then classes app.txt as "Same" or
    # "Modified" (equal size and mtime) and skips it, which made this test flaky.
    newer = (base / "app.txt").stat().st_mtime_ns + 2_000_000_000
    os.utime(staging / "app.txt", ns=(newer, newer))
    script = u.create_update_script(staging, restart=False)
    args = u._script_args(staging, restart=False)
    args[2] = "99999999"  # nonexistent PID; never kill the test runner
    r = subprocess.run([str(script)] + args, capture_output=True, timeout=60)
    assert r.returncode == 0, r.stdout
    assert (base / "app.txt").read_text() == "new"
    assert (base / "config" / "settings.yaml").read_text() == "user: mine"
    assert (base / "data" / "d.txt").read_text() == "userdata"
