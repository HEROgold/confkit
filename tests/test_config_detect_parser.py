"""Test that a scope picks its parser by the file's extension."""
from __future__ import annotations

from pathlib import Path

import pytest

from confkit.config import Config as OG
from confkit.ext.parsers import MsgspecParser
from confkit.parsers import IniParser
from confkit.scope import ConfigScope


def test_detect_parser_ini() -> None:
    assert isinstance(ConfigScope(Path("test.ini")).parser, IniParser)

def test_detect_parser_msgspec() -> None:
    assert isinstance(ConfigScope(Path("test.yaml")).parser, MsgspecParser)

def test_detect_parser_unsupported() -> None:
    with pytest.raises(ValueError, match="Unsupported config file extension"):
        _ = ConfigScope(Path("test.unsupported")).parser

def test_detect_parser_no_file_unset() -> None:
    class Unbound(OG): ...

    with pytest.raises(ValueError, match="Config file is not set"):
        _ = Unbound.scope
