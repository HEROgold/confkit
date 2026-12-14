"""Module for a config descriptor.

The Config descriptor is used to read and write config values from a ConfigParser object.
It is used to create a descriptor for config values, preserving type information.
It also provides a way to set default values and to set config values using decorators.
"""
from __future__ import annotations

import warnings
from functools import wraps
from types import NoneType
from typing import TYPE_CHECKING, Any, ClassVar, Generic, Literal, ParamSpec, TypeVar, overload

from typing_extensions import deprecated

from confkit.parsers import EnvParser, IniParser
from confkit.watcher import FileWatcher

from .data_types import BaseDataType, Optional
from .event import SettingChange, Subscribers
from .exceptions import InvalidConverterError, InvalidDefaultError
from .sentinels import UNSET

if TYPE_CHECKING:
    from collections.abc import Callable, Generator
    from pathlib import Path

    from confkit.parsers import ConfkitParser

# Type variables for Python 3.10+ (pre-PEP 695) compatibility
VT = TypeVar("VT")
OVT = TypeVar("OVT")  # Separate TypeVar for nested generic to avoid scope collision
F = TypeVar("F")
P = ParamSpec("P")

class ConfigContainerMeta(type):
    """Metaclass for Config to "force" __set__ to be called on class variables."""

    def __setattr__(cls, key: str, value: object) -> None:
        """Set the value of the attribute on the class."""
        attr = cls.__dict__.get(key)
        if isinstance(attr, Config):
            attr.__set__(cls, value)
        else:
            super().__setattr__(key, value)

class Config(Generic[VT]):
    """A descriptor for config values, preserving type information.

    the ValueType (VT) is the type you want the config value to be.
    """

    validate_types: ClassVar[bool] = True
    """Validate that the converter returns the same type as the default value. (not strict)"""
    write_on_edit: ClassVar[bool] = True
    """Write to the config file when updating a value."""
    create_file: ClassVar[bool] = True
    """Create the config file when it doesn't exist. When False, confkit writes to the file only while it exists,
    checked on every write, and otherwise keeps changes and defaults in memory."""
    optional: bool = False
    """If True, allows None as an extra type when validating types. (both instance and class variables.)"""
    file_changed: ClassVar[Subscribers[[tuple[SettingChange, ...]], object]] = Subscribers()
    """Notified with every setting whose text changed, once per change to this scope's file.

    confkit notices a change, and re-reads the file, when a setting of this scope is read or set after it.
    Every class sharing a scope shares this event; :meth:`set_file` gives a new scope its own.
    """

    _parser: ConfkitParser = UNSET
    _file: Path = UNSET
    _has_read_config: bool = False
    _parser_given: ClassVar[bool] = False
    """Whether the parser was handed in (set_parser), so the next set_file keeps it instead of picking one."""
    _descriptors: ClassVar[list[Config[Any]]]
    """The descriptors created from this class itself, not its subclasses; set on first use."""
    _data_type: BaseDataType[VT]

    if TYPE_CHECKING:
        # Overloads for type checkers to understand the different settings of the Config descriptors.
        @overload # Custom data type, like Enum's or custom class.
        def __init__(self, default: BaseDataType[VT]) -> None: ...
        @overload
        def __init__(self, default: VT) -> None: ...
        # Specify the states of optional explicitly for type checkers.
        @overload
        def __init__(self: Config[OVT], default: OVT, *, optional: Literal[False]) -> None: ...
        @overload
        def __init__(self: Config[OVT], default: BaseDataType[OVT], *, optional: Literal[False]) -> None: ...
        @overload
        def __init__(self: Config[OVT | None], default: OVT, *, optional: Literal[True]) -> None: ...
        @overload
        def __init__(self: Config[OVT | None], default: BaseDataType[OVT], *, optional: Literal[True]) -> None: ...

    def __init__(
        self,
        default: VT | BaseDataType[VT] | None = UNSET,
        *,
        optional: bool = False,
    ) -> None:
        """Initialize the config descriptor with a default value.

        Validate that parser and filepath are present.
        """
        cls = self.__class__
        self.optional = optional or cls.optional # Be truthy when either one is true.


        if not self.optional and default is UNSET:
            msg = "Default value cannot be None when optional is False."
            raise InvalidDefaultError(msg)

        self._load_scope()
        self._initialize_data_type(default)
        self._validate_init()

    def __init_subclass__(
        cls,
        *,
        file: Path | None = None,
        parser: Callable[[], ConfkitParser] | None = None,
        write_on_edit: bool | None = None,
        create_file: bool | None = None,
        validate_types: bool | None = None,
    ) -> None:
        """Declare a scope in the class statement: ``class AppConfig(Config[T], file=Path("app.ini")): ...``.

        Nothing is copied from the parent: a subclass inherits its settings and its scope (file, parser, watcher)
        through normal attribute lookup, until ``file`` (or :meth:`set_file`) gives it a scope of its own.
        ``parser`` builds this class's parser, called once, so each class gets its own; it needs ``file``.
        ``write_on_edit``, ``create_file`` and ``validate_types`` set those class values; left out, they are inherited.
        """
        super().__init_subclass__()
        if parser is not None and file is None:
            msg = f"{cls.__name__}: the parser keyword needs the file keyword."
            raise TypeError(msg)
        if write_on_edit is not None:
            cls.write_on_edit = write_on_edit
        if create_file is not None:
            cls.create_file = create_file
        if validate_types is not None:
            cls.validate_types = validate_types
        if file is not None:
            cls.set_file(file, parser=parser() if parser is not None else None)
        if "on_file_change" in vars(cls):
            warnings.warn(
                f"{cls.__name__}.on_file_change is deprecated; subscribe to {cls.__name__}.file_changed instead.",
                DeprecationWarning,
                stacklevel=2,
            )

    def __set_name__(self, owner: type, name: str) -> None:
        """Set the name of the attribute to the name of the descriptor."""
        self.name = name
        self._section = self._build_section_name(owner)
        self._setting = name
        self._ensure_option()
        cls = self.__class__
        if "_descriptors" not in vars(cls):
            cls._descriptors = []
        cls._descriptors.append(self)
        self._original_value = cls._parser.get(self._section, self._setting) or self._data_type.default
        self.private = f"_{self._section}_{self._setting}_{self.name}"

    def __get__(self, obj: object, obj_type: object) -> VT:
        """Get the value of the attribute."""
        # obj_type is the class in which the variable is defined
        # so it can be different than type of VT
        # but we don't need obj or it's type to get the value from config in our case.
        self._load_scope()
        self._ensure_option()  # after a rebind, the new file may not hold this setting yet
        old = self._data_type.value
        if self._reload_if_changed():
            self.on_file_change("get", old, self.convert(self._parser.get(self._section, self._setting)))

        self.validate_strict_type()
        return self.__converted_value  # This is already used when checking type validation, so it's safe to return it.

    def __set__(self, obj: object, value: VT) -> None:
        """Set the value of the attribute."""
        self._load_scope()
        if self._reload_if_changed():
            self.on_file_change("set", self._data_type.value, value)

        self._data_type.value = value
        cls = self.__class__
        cls._set(self._section, self._setting, self._data_type)
        setattr(obj, self.private, value)

    def convert(self, value: str) -> VT:
        """Convert the value to the desired type using the given converter method."""
        return self._data_type.convert(value)

    def validate_strict_type(self) -> None:
        """Validate the type of the converter matches the desired type."""
        if self._data_type.convert is UNSET:
            msg = "Converter is not set."
            raise InvalidConverterError(msg)

        cls = self.__class__
        self.__config_value = cls._parser.get(self._section, self._setting)
        self.__converted_value = self.convert(self.__config_value)

        if not cls.validate_types:
            return

        self.__converted_type = type(self.__converted_value)
        default_value_type = type(self._data_type.default)

        is_optional = self.optional or isinstance(self._data_type, Optional)
        if (is_optional) and self.__converted_type in (default_value_type, NoneType):
            # Allow None or the same type as the default value to be returned by the converter when _optional is True.
            return
        if self.__converted_type is not default_value_type:
            msg = f"Converter does not return the same type as the default value <{default_value_type}> got <{self.__converted_type}>."  # noqa: E501
            raise InvalidConverterError(msg)

        # Set the data_type value. ensuring validation works as expected.
        self._data_type.value = self.__converted_value
        if not self._data_type.validate():
            msg = f"Invalid value for {self._section}.{self._setting}: {self.__converted_value}"
            raise InvalidConverterError(msg)

    def on_file_change(self, origin: Literal["get", "set"], old: VT, new: VT) -> None:
        """Triggered when the config file changes. Deprecated: subscribe to :attr:`file_changed` instead.

        Called only for the setting being read or set when the change is noticed, after the file is re-read.
        On ``get``, ``new`` is the value now in the file; on ``set``, it is the value being set.
        The `origin` parameter indicates whether the change was triggered by a `get` or `set` operation.
        """

    @classmethod
    @deprecated("Avoid using set_parser. Confkit will automatically assign a parser based on the file extension. In 2.0 this will be a private method.")  # noqa: E501
    def set_parser(cls, parser: ConfkitParser) -> None:
        """Set the parser for ALL descriptor instances (of this type/class)."""
        if cls is Config:
            cls._warn_base_class_usage()
        cls._parser = parser
        cls._parser_given = True
        cls._has_read_config = False

    @classmethod
    def set_file(cls, file: Path, parser: ConfkitParser | None = None) -> None:
        """Give this class and its subclasses a scope of their own: ``file``, a parser for it, and a watcher.

        The parser is ``parser`` when given, else one picked by the file's extension when a descriptor first
        needs it. A subclass that never calls ``set_file`` shares this scope, including the parser.
        Binding the file this class already has keeps the scope as it is.
        Descriptors created before a rebind use the new file; a setting it lacks gets its default written there.
        """
        if cls is Config:
            cls._warn_base_class_usage()
        given = parser is not None or vars(cls).get("_parser_given", False)
        if not given and vars(cls).get("_file") == file:
            return
        if parser is not None:
            cls._parser = parser
        elif not given:
            cls._parser = UNSET
        cls._parser_given = False
        if "file_changed" not in vars(cls):
            cls.file_changed = Subscribers()
        cls._file = file
        cls._has_read_config = False
        cls._watcher = FileWatcher(file)

    @classmethod
    def validate_file(cls) -> None:
        """Validate the config file."""
        if cls._file is UNSET:
            msg = f"Config file is not set. use {cls.__name__}.set_file() to set it."
            raise ValueError(msg)

    @classmethod
    def validate_parser(cls) -> None:
        """Validate the config parser."""
        if cls._parser is UNSET:
            msg = f"Config parser is not set. use {cls.__name__}.set_parser() to set it."
            raise ValueError(msg)


    @classmethod
    def write(cls) -> None:
        """Write the config parser to the file. With ``create_file`` False, a missing file is left missing."""
        cls.validate_file()
        if not cls.create_file and not cls._file.exists():
            return
        with cls._file.open("w") as f:
            cls._parser.write(f)
        cls._mark_file_seen()

    @classmethod
    def set(cls, section: str, setting: str, value: VT) -> Callable[[Callable[P, F]], Callable[P, F]]:
        """Set a config value using this descriptor."""

        def wrapper(func: Callable[P, F]) -> Callable[P, F]:
            @wraps(func)
            def inner(*args: P.args, **kwargs: P.kwargs) -> F:
                cls._set(section, setting, value)
                return func(*args, **kwargs)

            return inner
        return wrapper


    @classmethod
    def with_setting(cls, setting: Config[OVT]) -> Callable[[Callable[P, F]], Callable[P, F]]:
        """Insert a config value into **kwargs to the wrapped method/function using this decorator."""
        def wrapper(func: Callable[P, F]) -> Callable[P, F]:
            @wraps(func)
            def inner(*args: P.args, **kwargs: P.kwargs) -> F:
                kwargs[setting.name] = setting.convert(cls._parser.get(setting._section, setting._setting))
                return func(*args, **kwargs)

            return inner
        return wrapper


    @classmethod
    def with_kwarg(
        cls, section: str, setting: str, name: str | None = None, default: VT = UNSET,
    ) -> Callable[[Callable[P, F]], Callable[P, F]]:
        """Insert a config value into **kwargs to the wrapped method/function using this descriptor.

        Use kwarg.get(`name`) to get the value.
        `name` is the name the kwarg gets if passed, if None, it will be the same as `setting`.
        Section parameter is just for finding the config value.
        """
        if name is None:
            name = setting
        if default is UNSET and not cls._parser.has_option(section, setting):
            msg = f"Config value {section=} {setting=} is not set. and no default value is given."
            raise ValueError(msg)

        def wrapper(func: Callable[P, F]) -> Callable[P, F]:
            @wraps(func)
            def inner(*args: P.args, **kwargs: P.kwargs) -> F:
                if default is not UNSET:
                    cls._set_default(section, setting, default)
                kwargs[name] = cls._parser.get(section, setting)
                return func(*args, **kwargs)

            return inner
        return wrapper

    @classmethod
    def default(cls, section: str, setting: str, value: VT) -> Callable[[Callable[P, F]], Callable[P, F]]:
        """Set a default config value if none are set yet using this descriptor."""
        def wrapper(func: Callable[P, F]) -> Callable[P, F]:
            @wraps(func)
            def inner(*args: P.args, **kwargs: P.kwargs) -> F:
                cls._set_default(section, setting, value)
                return func(*args, **kwargs)

            return inner
        return wrapper

    def _initialize_data_type(self, default: VT | BaseDataType[VT] | None) -> None:
        """Initialize the data type based on the default value."""
        if not self.optional and default is not None:
            self._data_type = BaseDataType[VT].cast(default)
        else:
            # pyrefly: ignore [bad-assignment]
            self._data_type = BaseDataType[VT].cast_optional(default)

    def _validate_init(self) -> None:
        """Validate the config descriptor, ensuring it's properly set up."""
        self.validate_file()
        self.validate_parser()

    def _ensure_section(self) -> None:
        """Ensure the section exists in the config file. Creates one if it doesn't exist."""
        if not self._parser.has_section(self._section):
            self._parser.add_section(self._section)

    def _ensure_option(self) -> None:
        """Ensure the option exists in the config file. Creates one if it doesn't exist."""
        self._ensure_section()
        if not self._parser.has_option(self._section, self._setting):
            cls = self.__class__
            cls._set(self._section, self._setting, self._data_type)

    def _reload_if_changed(self) -> bool:
        """Re-read this scope's file if it changed on disk, and notify :attr:`file_changed` of changed settings.

        Return whether the file had changed.
        """
        if not self._watcher.changed():
            return False
        cls = type(self)
        descriptors = {(d._section, d._setting): d for d in cls._scope_descriptors()}  # noqa: SLF001
        before = {key: d._raw() for key, d in descriptors.items()}  # noqa: SLF001
        self._parser.read(self._file)
        self._watcher.mark_seen()
        changes = tuple(
            SettingChange(section, setting, before[section, setting], new)
            for (section, setting), d in descriptors.items()
            if (new := d._raw()) != before[section, setting]  # noqa: SLF001
        )
        if changes:
            cls.file_changed.notify(changes)
        return True

    def _raw(self) -> str:
        """Return this setting's text as the parser holds it."""
        return self._parser.get(self._section, self._setting, fallback="")

    @classmethod
    def _load_scope(cls) -> None:
        """Give this class's scope a parser that has read its file, once per scope.

        Both are stored on the class that owns the scope, so every class sharing it uses one parser and one read.
        Reading before anything is written avoids overwriting settings that are already in the file.
        """
        owner = cls._scope_owner()
        if not owner._parser:  # noqa: SLF001
            owner._detect_parser()  # noqa: SLF001
        if not owner._has_read_config:  # noqa: SLF001
            owner._parser.read(owner._file)  # noqa: SLF001
            owner._has_read_config = True  # noqa: SLF001
            owner._mark_file_seen()  # noqa: SLF001

    @classmethod
    def _scope_descriptors(cls) -> Generator[Config[Any]]:
        """Yield every descriptor that uses this class's scope, from the owner and the subclasses that share it."""
        owner = cls._scope_owner()
        pending: list[type[Config[Any]]] = [owner]
        while pending:
            klass = pending.pop()
            if klass._scope_owner() is owner:  # noqa: SLF001
                yield from vars(klass).get("_descriptors", ())
                pending.extend(klass.__subclasses__())

    @classmethod
    def _mark_file_seen(cls) -> None:
        """Record the file as it is now, after confkit read or wrote it, so only later edits count as changes."""
        if watcher := getattr(cls, "_watcher", None):  # a class whose _file was set without set_file has none
            watcher.mark_seen()

    @classmethod
    def _scope_owner(cls) -> type[Config[Any]]:
        """Return the nearest class, this one included, that set its own file: the one that owns this scope."""
        for klass in cls.__mro__:
            if issubclass(klass, Config) and "_file" in vars(klass):
                return klass
        return cls

    @classmethod
    def _detect_parser(cls) -> None:
        """Set the parser for descriptors based on the file extension of cls._file.

        Uses msgspec-based parsers for yaml, json, toml. Defaults to dict structure.
        Only sets the parser if there is no parser set.
        """
        if cls._file is UNSET:
            msg = "Config file is not set. Use `set_file()`."
            raise ValueError(msg)
        match cls._file.suffix.lower():
            case ".ini":
                cls._parser = IniParser()
            case ".yaml" | ".yml" | ".json" | ".toml":
                from confkit.ext.parsers import MsgspecParser  # noqa: PLC0415  Only import if actually used.
                cls._parser = MsgspecParser()
            case ".env":
                cls._parser = EnvParser()
            case _:
                msg = f"Unsupported config file extension: {cls._file.suffix.lower()}"
                raise ValueError(msg)

    @classmethod
    def _set(cls, section: str, setting: str, value: VT | BaseDataType[VT] | BaseDataType[VT | None]) -> None:
        """Set a config value, and write it to the file."""
        if not cls._parser.has_section(section):
            cls._parser.add_section(section)

        cls._parser.set(section, setting, value)

        if cls.write_on_edit:
            cls.write()

    @classmethod
    def _set_default(cls, section: str, setting: str, value: VT) -> None:
        if cls._parser.get(section, setting, fallback=UNSET) is UNSET:
            cls._set(section, setting, value)

    @staticmethod
    def _warn_base_class_usage() -> None:
        """Warn users that setting parser/file on the base class can lead to unexpected behavior.
        Tell the user to subclass <Config> first.
        """  # noqa: D205
        warnings.warn("<Config> is the base class. Subclass <Config> to avoid unexpected behavior.", stacklevel=2)

    @staticmethod
    def _build_section_name(owner: type) -> str:
        """Build a section name from the class hierarchy using dot notation.

        Strips out function-local scope markers like <locals>.
        """
        if qualname := getattr(owner, "__qualname__", None):
            split_at = qualname.find("<locals>.")
            if split_at != -1:
                qualname = qualname[split_at + len("<locals>.") :]
            return ".".join(
                part
                for part in qualname.split(".")
            )
        return owner.__name__
