"""Module that provides the main interface for the confkit package.

It includes the Config class and various data types used for configuration values.
"""
from __future__ import annotations

from .config import Config, ConfigContainerMeta
from .data_types import (
    BaseDataType,
    Binary,
    Boolean,
    Date,
    DateTime,
    Dict,
    Enum,
    Float,
    Hex,
    Integer,
    IntEnum,
    IntFlag,
    List,
    NoneType,
    Octal,
    Optional,
    Set,
    StrEnum,
    String,
    Time,
    TimeDelta,
    Tuple,
)
from .event import Event, SettingChange, Subscribers
from .exceptions import ConfigPathConflictError, InvalidConverterError, InvalidDefaultError
from .scope import ConfigScope

__all__ = [
    "BaseDataType",
    "Binary",
    "Boolean",
    "Config",
    "ConfigContainerMeta",
    "ConfigPathConflictError",
    "ConfigScope",
    "Date",
    "DateTime",
    "Dict",
    "Enum",
    "Event",
    "Float",
    "Hex",
    "IntEnum",
    "IntFlag",
    "Integer",
    "InvalidConverterError",
    "InvalidDefaultError",
    "List",
    "NoneType",
    "Octal",
    "Optional",
    "Set",
    "SettingChange",
    "StrEnum",
    "String",
    "Subscribers",
    "Time",
    "TimeDelta",
    "Tuple",
]
