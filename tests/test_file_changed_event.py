"""A scope re-reads its file when it changed on disk, and tells file_changed subscribers what changed."""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from confkit.config import Config
from confkit.event import Event, SettingChange, Subscribers

if TYPE_CHECKING:
    from pathlib import Path


def edit(path: Path, text: str) -> None:
    """Write ``text`` as an operator would, with an mtime the watcher can't miss."""
    path.write_text(text)
    stat = path.stat()
    os.utime(path, (stat.st_atime, stat.st_mtime + 5))


def test_subscribers_call_consumers_in_order_and_return_their_results() -> None:
    event: Event[[int], int] = Subscribers()

    def double(x: int) -> int:
        return x * 2

    def square(x: int) -> int:
        return x * x

    event.subscribe(double)
    event.subscribe(square)
    event.subscribe(double)  # already subscribed: still called once
    assert list(event.notify(3)) == [6, 9]

    event.unsubscribe(double)
    event.unsubscribe(double)  # not subscribed: nothing to do
    assert list(event.notify(3)) == [9]


def test_one_notification_lists_every_changed_setting(tmp_path: Path) -> None:
    path = tmp_path / "scope.ini"

    class Scope(Config): ...

    Scope.set_file(path)

    class Settings:
        a = Scope(1)
        b = Scope(1)
        c = Scope(1)

    received: list[tuple[SettingChange, ...]] = []
    Scope.file_changed.subscribe(received.append)
    _ = Settings.a

    edit(path, "[Settings]\na = 5\nb = 6\nc = 1\n")
    assert Settings.a == 5
    assert Settings.b == 6
    assert received == [(SettingChange("Settings", "a", "1", "5"), SettingChange("Settings", "b", "1", "6"))]


def test_set_after_an_edit_keeps_the_edit(tmp_path: Path) -> None:
    path = tmp_path / "scope.ini"

    class Scope(Config): ...

    Scope.set_file(path)

    class Settings:
        a = Scope(1)
        b = Scope(1)

    _ = Settings.a
    edit(path, "[Settings]\na = 1\nb = 6\n")
    Settings().a = 2
    assert path.read_text().replace("\n\n", "\n").strip() == "[Settings]\na = 2\nb = 6"


def test_touching_the_file_without_changing_a_value_notifies_nobody(tmp_path: Path) -> None:
    path = tmp_path / "scope.ini"

    class Scope(Config): ...

    Scope.set_file(path)

    class Settings:
        a = Scope(1)

    received: list[tuple[SettingChange, ...]] = []
    Scope.file_changed.subscribe(received.append)
    _ = Settings.a
    edit(path, path.read_text())
    _ = Settings.a
    assert received == []


def test_subclass_on_the_same_file_shares_the_event(tmp_path: Path) -> None:
    class Parent(Config): ...

    Parent.set_file(tmp_path / "parent.ini")

    class Shared(Parent): ...

    class Own(Parent): ...

    Own.set_file(tmp_path / "own.ini")

    assert Shared.file_changed is Parent.file_changed
    assert Own.file_changed is not Parent.file_changed


def test_change_in_a_subclass_setting_reaches_the_scope_subscribers(tmp_path: Path) -> None:
    path = tmp_path / "parent.ini"

    class Parent(Config): ...

    Parent.set_file(path)

    class Child(Parent): ...

    class Settings:
        a = Parent(1)
        b = Child(1)

    received: list[tuple[SettingChange, ...]] = []
    Parent.file_changed.subscribe(received.append)
    _ = Settings.a
    edit(path, "[Settings]\na = 1\nb = 9\n")
    _ = Settings.a
    assert received == [(SettingChange("Settings", "b", "1", "9"),)]


def test_on_file_change_gets_the_value_read_from_the_file(tmp_path: Path) -> None:
    path = tmp_path / "scope.ini"
    seen: list[tuple[str, object, object]] = []

    with pytest.warns(DeprecationWarning, match="file_changed"):

        class Scope(Config):
            def on_file_change(self, origin: str, old: object, new: object) -> None:  # ty: ignore[invalid-method-override]
                seen.append((origin, old, new))

    Scope.set_file(path)

    class Settings:
        a = Scope(1)

    _ = Settings.a
    seen.clear()
    edit(path, "[Settings]\na = 5\n")
    _ = Settings.a
    assert seen == [("get", 1, 5)]


def test_optional_file_created_later_is_read(tmp_path: Path) -> None:
    path = tmp_path / "optional.ini"

    class Optional(Config):
        create_file = False

    Optional.set_file(path)

    class Settings:
        a = Optional(1)

    received: list[tuple[SettingChange, ...]] = []
    Optional.file_changed.subscribe(received.append)
    assert Settings.a == 1
    edit(path, "[Settings]\na = 4\n")
    assert Settings.a == 4
    assert received == [(SettingChange("Settings", "a", "1", "4"),)]


def test_a_failing_subscriber_fails_the_read(tmp_path: Path) -> None:
    path = tmp_path / "scope.ini"

    class Scope(Config): ...

    Scope.set_file(path)

    class Settings:
        a = Scope(1)

    def fail(_changes: tuple[SettingChange, ...]) -> None:
        msg = "subscriber failed"
        raise RuntimeError(msg)

    Scope.file_changed.subscribe(fail)
    _ = Settings.a
    edit(path, "[Settings]\na = 2\n")
    with pytest.raises(RuntimeError, match="subscriber failed"):
        _ = Settings.a
