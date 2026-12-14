"""create_file=False: confkit never creates the file, and writes to it only while it exists."""
from __future__ import annotations

from typing import TYPE_CHECKING

from confkit.config import Config
from confkit.watcher import FileWatcher

if TYPE_CHECKING:
    from pathlib import Path


def test_watcher_treats_a_missing_file_as_unchanged(tmp_path: Path) -> None:
    assert FileWatcher(tmp_path / "missing.ini").has_changed() is False


def test_missing_file_is_not_created(tmp_path: Path) -> None:
    path = tmp_path / "optional.ini"

    class Optional(Config):
        create_file = False

    Optional.set_file(path)

    class Settings:
        value = Optional(1)

    assert Settings.value == 1
    Settings().value = 2
    assert Settings.value == 2
    assert not path.exists()


def test_existing_file_is_read_and_written(tmp_path: Path) -> None:
    path = tmp_path / "optional.ini"
    path.write_text("[Settings]\nkept = from-file\n")

    class Optional(Config):
        create_file = False

    Optional.set_file(path)

    class Settings:
        kept = Optional("default")
        added = Optional(1)

    assert Settings.kept == "from-file"
    assert path.read_text().replace("\n\n", "\n").strip() == "[Settings]\nkept = from-file\nadded = 1"


def test_deleted_file_is_not_recreated(tmp_path: Path) -> None:
    path = tmp_path / "optional.ini"
    path.write_text("")

    class Optional(Config):
        create_file = False

    Optional.set_file(path)

    class Settings:
        value = Optional(1)

    path.unlink()
    assert Settings.value == 1
    Settings().value = 3
    assert Settings.value == 3
    assert not path.exists()


def test_subclass_with_its_own_file_inherits_create_file(tmp_path: Path) -> None:
    class Optional(Config):
        create_file = False

    class Child(Optional): ...

    Child.set_file(tmp_path / "child.ini")

    class Settings:
        value = Child(1)

    assert Settings.value == 1
    assert not (tmp_path / "child.ini").exists()


def test_files_are_created_by_default(tmp_path: Path) -> None:
    class Scope(Config): ...

    Scope.set_file(tmp_path / "created.ini")

    class Settings:
        value = Scope(1)

    assert (tmp_path / "created.ini").exists()
