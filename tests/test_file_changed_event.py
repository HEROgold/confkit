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


def test_a_change_converts_old_and_new_text_with_the_settings_type(tmp_path: Path) -> None:
    path = tmp_path / "typed.ini"

    class Typed(Config, file=path): ...

    class Settings:
        port = Typed(8080)
        debug = Typed(False)

    received: list[tuple[SettingChange, ...]] = []
    Typed.file_changed.subscribe(received.append)
    _ = Settings.port

    edit(path, "[Settings]\nport = 9090\ndebug = True\n")
    _ = Settings.port
    changes = {change.setting: change for change in received[0]}
    assert changes["port"].old_value == 8080
    assert changes["port"].new_value == 9090
    assert changes["debug"].old_value is False
    assert changes["debug"].new_value is True
    assert changes["port"].new == "9090"


def test_a_change_converts_only_when_asked(tmp_path: Path) -> None:
    path = tmp_path / "lazy.ini"

    class Lazy(Config, file=path): ...

    class Settings:
        port = Lazy(8080)

    received: list[tuple[SettingChange, ...]] = []
    Lazy.file_changed.subscribe(received.append)
    _ = Settings.port

    edit(path, "[Settings]\nport = not a number\n")
    with pytest.raises(ValueError, match="not a number"):
        _ = Settings.port
    (change,) = received[0]
    assert change.new == "not a number"
    with pytest.raises(ValueError, match="not a number"):
        _ = change.new_value


def test_a_change_made_by_hand_keeps_its_text() -> None:
    change = SettingChange("Settings", "name", "a", "b")
    assert (change.old_value, change.new_value) == ("a", "b")
    assert change == SettingChange("Settings", "name", "a", "b", convert=str.upper)
