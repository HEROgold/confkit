"""A scope declared in its class statement: file, parser and settings as class keywords."""
from __future__ import annotations

from typing import TYPE_CHECKING, TypeVar

import pytest

from confkit.config import Config
from confkit.parsers import IniParser

if TYPE_CHECKING:
    from pathlib import Path

T = TypeVar("T")


def test_file_keyword_binds_the_scope(tmp_path: Path) -> None:
    path = tmp_path / "app.ini"

    class App(Config, file=path): ...

    class Settings:
        value = App(1)

    assert Settings.value == 1
    assert path.read_text().replace("\n\n", "\n").strip() == "[Settings]\nvalue = 1"


def test_parser_keyword_builds_one_parser_per_class(tmp_path: Path) -> None:
    class First(Config, file=tmp_path / "first.ini", parser=IniParser): ...

    class Second(Config, file=tmp_path / "second.ini", parser=IniParser): ...

    assert isinstance(First.scope.parser, IniParser)
    assert First.scope.parser is not Second.scope.parser


def test_setting_keywords_set_the_class_values(tmp_path: Path) -> None:
    class Quiet(Config, file=tmp_path / "quiet.ini", write_on_edit=False, create_file=False, validate_types=False): ...

    assert Quiet.write_on_edit is False
    assert Quiet.create_file is False
    assert Quiet.validate_types is False


def test_base_without_a_file_passes_its_settings_on(tmp_path: Path) -> None:
    path = tmp_path / "leaf.ini"

    class OptionalFiles(Config, create_file=False): ...

    class Leaf(OptionalFiles, file=path): ...

    class Settings:
        value = Leaf(1)

    assert Settings.value == 1
    assert not path.exists()


def test_generic_subclass_takes_keywords(tmp_path: Path) -> None:
    class Typed(Config[T], file=tmp_path / "typed.ini"): ...

    class Settings:
        value = Typed(1)

    assert Settings.value == 1


def test_parser_without_a_file_is_rejected() -> None:
    with pytest.raises(TypeError, match="parser"):

        class NoFile(Config, parser=IniParser): ...
