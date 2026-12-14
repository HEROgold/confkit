"""FileWatcher: changed() asks whether the file changed since mark_seen(); neither does the other's job."""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from confkit.watcher import FileWatcher

if TYPE_CHECKING:
    from pathlib import Path


def bump(path: Path) -> None:
    stat = path.stat()
    os.utime(path, (stat.st_atime, stat.st_mtime + 5))


def test_changed_does_not_record(tmp_path: Path) -> None:
    path = tmp_path / "f.ini"
    path.write_text("")
    watcher = FileWatcher(path)
    assert watcher.changed() is True
    assert watcher.changed() is True


def test_mark_seen_records_the_file_as_it_is(tmp_path: Path) -> None:
    path = tmp_path / "f.ini"
    path.write_text("")
    watcher = FileWatcher(path)
    watcher.mark_seen()
    assert watcher.changed() is False
    bump(path)
    assert watcher.changed() is True


def test_missing_file_is_unchanged_and_counts_as_changed_when_it_appears(tmp_path: Path) -> None:
    path = tmp_path / "f.ini"
    watcher = FileWatcher(path)
    watcher.mark_seen()
    assert watcher.changed() is False
    path.write_text("")
    assert watcher.changed() is True


def test_has_changed_is_a_deprecated_check_and_record(tmp_path: Path) -> None:
    path = tmp_path / "f.ini"
    path.write_text("")
    watcher = FileWatcher(path)
    with pytest.deprecated_call():
        assert watcher.has_changed() is True
    with pytest.deprecated_call():
        assert watcher.has_changed() is False
