"""ConfigScope: one file, its parser, watcher, write policy and file_changed, shared by the classes bound to it."""
from __future__ import annotations

import os
from typing import TYPE_CHECKING

import pytest

from confkit.config import Config
from confkit.parsers import EnvParser, IniParser
from confkit.scope import ConfigScope

if TYPE_CHECKING:
    from pathlib import Path


def edit(path: Path, text: str) -> None:
    path.write_text(text)
    stat = path.stat()
    os.utime(path, (stat.st_atime, stat.st_mtime + 5))


# ---------- the scope on its own ----------


def test_parser_is_picked_by_extension(tmp_path: Path) -> None:
    assert isinstance(ConfigScope(tmp_path / "a.ini").parser, IniParser)
    assert isinstance(ConfigScope(tmp_path / "a.env").parser, EnvParser)


def test_unsupported_extension_raises_when_the_parser_is_needed(tmp_path: Path) -> None:
    scope = ConfigScope(tmp_path / "a.unknown")
    with pytest.raises(ValueError, match="Unsupported config file extension"):
        _ = scope.parser


def test_set_writes_unless_write_on_edit_is_off(tmp_path: Path) -> None:
    path = tmp_path / "a.ini"
    scope = ConfigScope(path)
    scope.set("Section", "key", "1")
    assert path.read_text().strip() == "[Section]\nkey = 1"

    quiet = ConfigScope(tmp_path / "b.ini", write_on_edit=False)
    quiet.set("Section", "key", "1")
    assert not (tmp_path / "b.ini").exists()


def test_write_leaves_a_missing_file_missing_without_create_file(tmp_path: Path) -> None:
    scope = ConfigScope(tmp_path / "a.ini", create_file=False)
    scope.set("Section", "key", "1")
    assert not (tmp_path / "a.ini").exists()


def test_refresh_reports_only_edits_by_someone_else(tmp_path: Path) -> None:
    path = tmp_path / "a.ini"
    path.write_text("[S]\nkey = 1\n")
    scope = ConfigScope(path)
    scope.load()
    assert scope.refresh() is False
    scope.set("S", "key", "2")  # confkit's own write
    assert scope.refresh() is False
    edit(path, "[S]\nkey = 3\n")
    assert scope.refresh() is True
    assert scope.parser.get("S", "key") == "3"


def test_rebind_to_the_same_file_keeps_everything(tmp_path: Path) -> None:
    scope = ConfigScope(tmp_path / "a.ini")
    parser = scope.parser
    scope.rebind(tmp_path / "a.ini")
    assert scope.parser is parser


def test_rebind_to_another_file_starts_over_but_keeps_subscribers(tmp_path: Path) -> None:
    scope = ConfigScope(tmp_path / "a.ini")
    parser = scope.parser
    subscribers = scope.file_changed
    scope.rebind(tmp_path / "b.ini")
    assert scope.file == tmp_path / "b.ini"
    assert scope.parser is not parser
    assert scope.file_changed is subscribers


# ---------- binding classes to a scope ----------


def test_set_file_gives_the_class_its_scope(tmp_path: Path) -> None:
    class App(Config): ...

    App.set_file(tmp_path / "app.ini")
    assert isinstance(App.scope, ConfigScope)
    assert App.scope.file == tmp_path / "app.ini"


def test_unbound_class_has_no_scope() -> None:
    class Unbound(Config): ...

    with pytest.raises(ValueError, match="Config file is not set"):
        _ = Unbound.scope


def test_subclass_shares_its_parent_scope(tmp_path: Path) -> None:
    class Parent(Config, file=tmp_path / "p.ini"): ...

    class Child(Parent): ...

    assert Child.scope is Parent.scope
    assert Child.file_changed is Parent.file_changed


def test_settings_move_with_a_subclass_that_binds_its_own_file(tmp_path: Path) -> None:
    class Parent(Config, file=tmp_path / "p.ini"): ...

    class Child(Parent): ...

    class Settings:
        value = Child(1)

    Child.set_file(tmp_path / "c.ini")
    received: list[object] = []
    Child.file_changed.subscribe(received.append)
    assert Settings.value == 1
    edit(tmp_path / "c.ini", "[Settings]\nvalue = 2\n")
    assert Settings.value == 2
    assert len(received) == 1


# ---------- write policy lives on the scope ----------


def test_policy_set_on_the_owner_updates_its_scope(tmp_path: Path) -> None:
    class Owner(Config, file=tmp_path / "o.ini"): ...

    Owner.write_on_edit = False
    assert Owner.scope.write_on_edit is False


def test_policy_set_on_a_class_sharing_the_scope_raises(tmp_path: Path) -> None:
    class Parent(Config, file=tmp_path / "p.ini"): ...

    class Child(Parent): ...

    with pytest.raises(AttributeError, match="Parent"):
        Child.write_on_edit = False
    assert Parent.write_on_edit is True


def test_policy_keyword_on_a_class_sharing_the_scope_raises(tmp_path: Path) -> None:
    class Parent(Config, file=tmp_path / "p.ini"): ...

    with pytest.raises(AttributeError, match="Parent"):

        class Child(Parent, create_file=False): ...


def test_policy_on_an_unbound_class_is_the_default_for_scopes_below_it(tmp_path: Path) -> None:
    class Quiet(Config):
        write_on_edit = False

    class Leaf(Quiet, file=tmp_path / "leaf.ini"): ...

    assert Leaf.scope.write_on_edit is False


def test_child_binding_its_own_file_starts_from_the_parent_policy(tmp_path: Path) -> None:
    class Parent(Config, file=tmp_path / "p.ini", write_on_edit=False): ...

    class Child(Parent, file=tmp_path / "c.ini"): ...

    assert Child.scope.write_on_edit is False
    Child.write_on_edit = True
    assert Parent.write_on_edit is False


def test_shared_file_has_one_write_policy(tmp_path: Path) -> None:
    path = tmp_path / "shared.ini"

    class Parent(Config, file=path, write_on_edit=False): ...

    class Child(Parent): ...

    class First:
        a = Child(1)

    class Second:
        b = Parent(2)

    First().a = 7
    Second().b = 3
    assert not path.exists()
