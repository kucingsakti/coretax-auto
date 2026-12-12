"""Tests for src/utils/download_watch.py"""
import threading
import time

from src.utils.download_watch import (
    list_completed_files,
    wait_for_new_file,
    wait_for_partials_to_settle,
)


def test_ignores_lock_and_partial_files(tmp_path):
    for n in ["a.xlsx", "~$a.xlsx", "b.xlsx.crdownload", "c.xlsx.tmp"]:
        (tmp_path / n).write_bytes(b"x")
    (tmp_path / "empty.xlsx").write_bytes(b"")
    assert list_completed_files(tmp_path, ".xlsx") == {tmp_path / "a.xlsx"}


def test_list_completed_files_missing_dir(tmp_path):
    assert list_completed_files(tmp_path / "nope", ".xlsx") == set()


def test_wait_for_new_file_detects_by_set_diff(tmp_path):
    a = tmp_path / "a.xlsx"
    a.write_bytes(b"x")
    before = list_completed_files(tmp_path, ".xlsx")

    def writer():
        time.sleep(0.3)
        (tmp_path / "b.xlsx").write_bytes(b"y")

    t = threading.Thread(target=writer)
    t.start()
    result = wait_for_new_file(tmp_path, ".xlsx", before, 5, lambda: False, poll=0.1)
    t.join()
    assert result == tmp_path / "b.xlsx"


def test_wait_for_new_file_returns_oldest_new(tmp_path):
    import os

    new1 = tmp_path / "new1.pdf"
    new2 = tmp_path / "new2.pdf"
    new1.write_bytes(b"x")
    new2.write_bytes(b"x")
    os.utime(new1, (2000, 2000))
    os.utime(new2, (1000, 1000))
    result = wait_for_new_file(tmp_path, ".pdf", set(), 2, lambda: False, poll=0.1)
    assert result == new2


def test_wait_for_new_file_times_out(tmp_path):
    t = time.monotonic()
    assert wait_for_new_file(tmp_path, ".pdf", set(), 0.3, lambda: False, poll=0.1) is None
    assert time.monotonic() - t < 2


def test_wait_for_new_file_honours_stop(tmp_path):
    t = time.monotonic()
    assert wait_for_new_file(tmp_path, ".pdf", set(), 30, lambda: True, poll=0.1) is None
    assert time.monotonic() - t < 1


def test_wait_for_partials_to_settle(tmp_path):
    partial = tmp_path / "x.pdf.crdownload"
    partial.write_bytes(b"x")

    def remover():
        time.sleep(0.3)
        partial.unlink()

    th = threading.Thread(target=remover)
    th.start()
    t = time.monotonic()
    wait_for_partials_to_settle(tmp_path, 5)
    th.join()
    assert not partial.exists()
    assert time.monotonic() - t < 3


def test_wait_for_partials_to_settle_timeout(tmp_path):
    (tmp_path / "x.pdf.crdownload").write_bytes(b"x")
    t = time.monotonic()
    wait_for_partials_to_settle(tmp_path, 0.3)
    assert time.monotonic() - t < 2


def test_settle_returns_true_when_no_partials(tmp_path):
    assert wait_for_partials_to_settle(tmp_path, 1) is True


def test_settle_returns_false_on_timeout(tmp_path):
    (tmp_path / "x.pdf.crdownload").write_bytes(b"x")
    assert wait_for_partials_to_settle(tmp_path, 0.3) is False


def test_settle_honours_stop(tmp_path):
    (tmp_path / "x.pdf.crdownload").write_bytes(b"x")
    t = time.monotonic()
    assert wait_for_partials_to_settle(tmp_path, 30, lambda: True) is False
    assert time.monotonic() - t < 1
