"""set_file starts a scope: one file, one parser, one read, one watcher, shared by every class that inherits it."""
from __future__ import annotations

from typing import TYPE_CHECKING

from confkit.config import Config
from confkit.parsers import IniParser

if TYPE_CHECKING:
    from pathlib import Path


def sections(path: Path) -> str:
    return path.read_text().replace("\n\n", "\n").strip()


def test_child_defined_before_its_parent_is_bound(tmp_path: Path) -> None:
    class Base(Config): ...

    class Child(Base): ...

    Base.set_file(tmp_path / "base.ini")

    class Settings:
        value = Child(1)

    assert Settings.value == 1
    assert sections(tmp_path / "base.ini") == "[Settings]\nvalue = 1"


def test_parent_and_child_on_one_file_share_one_parser(tmp_path: Path) -> None:
    class Parent(Config): ...

    Parent.set_file(tmp_path / "shared.ini")

    class Child(Parent): ...

    class First:
        a = Child(1)  # the child makes the first descriptor

    class Second:
        b = Parent(2)

    First().a = 7
    Second().b = 3

    assert Parent.scope.parser is Child.scope.parser
    assert sections(tmp_path / "shared.ini") == "[First]\na = 7\n[Second]\nb = 3"


def test_child_bound_to_its_own_file_gets_its_own_parser(tmp_path: Path) -> None:
    (tmp_path / "child.ini").write_text("[Operator]\nvalue = 99\n")

    class Parent(Config): ...

    Parent.set_file(tmp_path / "parent.ini")

    class ParentSettings:
        x = Parent(1)

    class Child(Parent): ...

    Child.set_file(tmp_path / "child.ini")

    class Operator:
        value = Child(2)

    assert Parent.scope.parser is not Child.scope.parser
    assert Operator.value == 99
    Parent.write()
    assert sections(tmp_path / "parent.ini") == "[ParentSettings]\nx = 1"
    assert sections(tmp_path / "child.ini") == "[Operator]\nvalue = 99"


def test_rebinding_reads_the_new_file(tmp_path: Path) -> None:
    (tmp_path / "new.ini").write_text("[Settings]\nvalue = 42\n")

    class Scope(Config): ...

    Scope.set_file(tmp_path / "old.ini")

    class Settings:
        value = Scope(1)

    Scope.set_file(tmp_path / "new.ini")
    assert Settings.value == 42


def test_rebinding_to_a_file_without_the_setting_writes_its_default(tmp_path: Path) -> None:
    (tmp_path / "empty.ini").write_text("")

    class Scope(Config): ...

    Scope.set_file(tmp_path / "old.ini")

    class Settings:
        value = Scope(1)

    Scope.set_file(tmp_path / "empty.ini")
    assert Settings.value == 1
    assert sections(tmp_path / "empty.ini") == "[Settings]\nvalue = 1"


def test_binding_the_same_file_again_keeps_the_scope(tmp_path: Path) -> None:
    class Scope(Config): ...

    Scope.set_file(tmp_path / "same.ini")

    class Settings:
        value = Scope(1)

    parser = Scope.scope.parser
    Settings().value = 5
    Scope.set_file(tmp_path / "same.ini")
    assert Scope.scope.parser is parser
    assert Settings.value == 5


def test_parser_passed_to_set_file_is_used(tmp_path: Path) -> None:
    class Scope(Config): ...

    parser = IniParser()
    Scope.set_file(tmp_path / "given.ini", parser=parser)

    class Settings:
        value = Scope(1)

    assert Scope.scope.parser is parser
    assert parser.get("Settings", "value") == "1"
