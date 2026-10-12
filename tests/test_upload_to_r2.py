import zipfile
from pathlib import PurePosixPath

import pytest

import src
from src.upload_to_r2 import (
    DEFAULT_ZIP_EXCLUDES,
    build_manifest,
    generate_zip_from_directory_with_excludes,
    resolve_release_version,
    should_exclude,
)


@pytest.mark.parametrize("path,expected", [
    ("config/settings.yaml", True), ("config/settings.yaml.example", False),
    ("config/settings.yaml.bak1", True),
    ("logs/app.log", True), ("data/pdf/a.pdf", True), ("src/x/__pycache__/a.pyc", True),
    (".git/HEAD", True), ("src/core/config.py", False), ("config/latest.json", False),
    ("tests/test_x.py", True), (".env", True), ("update_installer.bat", True),
])
def test_should_exclude(path, expected):
    assert should_exclude(PurePosixPath(path), DEFAULT_ZIP_EXCLUDES) is expected


def test_zip_from_project_dir_has_no_secrets(tmp_path):
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    (root / "data").mkdir()
    (root / "src").mkdir()
    (root / "config" / "settings.yaml").write_text("secret: 1")
    (root / "config" / "settings.yaml.example").write_text("x")
    (root / "data" / "x.pdf").write_text("pdf")
    (root / "src" / "a.py").write_text("print(1)")
    out = tmp_path / "out" / "r.zip"
    out.parent.mkdir()
    generate_zip_from_directory_with_excludes(root, out, DEFAULT_ZIP_EXCLUDES)
    names = zipfile.ZipFile(out).namelist()
    assert "src/a.py" in names
    assert "config/settings.yaml.example" in names
    assert not any(n.startswith(("config/settings.yaml", "data/")) and n != "config/settings.yaml.example" for n in names)


def test_directory_input_uses_package_version(tmp_path):
    d = tmp_path / "coretax-auto-v1.0.16"
    d.mkdir()
    assert resolve_release_version(d, None) == src.__version__


def test_directory_name_version_not_inferred(tmp_path):
    d = tmp_path / "coretax-auto-v9.9.9"
    d.mkdir()
    assert resolve_release_version(d, None) == src.__version__


def test_manifest_contains_sha256():
    m = build_manifest("https://x", "coretax-auto", "a.zip", "1.0.17", None, sha256="ab" * 32)
    assert m["sha256"] == "ab" * 32
