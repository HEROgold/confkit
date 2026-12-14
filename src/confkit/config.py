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

from .data_types import BaseDataType, Optional
from .exceptions import InvalidConverterError, InvalidDefaultError
from .scope import ConfigScope
from .sentinels import UNSET

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from confkit.event import SettingChange, Subscribers
    from confkit.parsers import ConfkitParser

# Type variables for Python 3.10+ (pre-PEP 695) compatibility
VT = TypeVar("VT")
OVT = TypeVar("OVT")  # Separate TypeVar for nested generic to avoid scope collision
F = TypeVar("F")
P = ParamSpec("P")

_WRITE_POLICY = ("write_on_edit", "create_file")


class ConfigContainerMeta(type):
    """Metaclass for Config to "force" __set__ to be called on class variables."""

    def __setattr__(cls, key: str, value: object) -> None:
        """Set the value of the attribute on the class."""
        attr = cls.__dict__.get(key)
        if isinstance(attr, Config):
            attr.__set__(cls, value)
        else:
            super().__setattr__(key, value)


class _WritePolicy:
    """A write-policy setting of a Config class, kept on the class's scope.

    On the class that owns the scope, it reads and sets the scope's value. On a class that shares another class's
    scope, setting it raises, because one file has one policy. On a class with no scope yet, it is the default
    for the scopes its subclasses create.
    """

    def __set_name__(self, owner: type, name: str) -> None:
        self.name = name
        self.default = f"_{name}_default"

    def __get__(self, cls: ConfigMeta | None, meta: type | None = None) -> bool:
        if cls is None:
            return self  # ty: ignore[invalid-explicit-return]
        if (scope := cls._scope) is not None:
            return getattr(scope, self.name)
        return getattr(cls, self.default)

    def __set__(self, cls: ConfigMeta, value: bool) -> None:  # noqa: FBT001  the descriptor protocol passes it positionally
        owner = cls._scope_owner()
        if owner is cls:
            setattr(cls.scope, self.name, value)
        elif owner is not None:
            msg = (
                f"{cls.__name__} shares {owner.__name__}'s scope, so its {self.name} is {owner.__name__}'s. "
                f"Set it on {owner.__name__}, or give {cls.__name__} its own file."
            )
            raise AttributeError(msg)
        else:
            setattr(cls, self.default, value)

    def __delete__(self, cls: ConfigMeta) -> None:
        if self.default not in vars(cls):
            raise AttributeError(self.name)
        delattr(cls, self.default)


class ConfigMeta(type):
    """Metaclass of :class:`Config`: gives each class its scope and keeps the write policy on it."""

    _scope: ConfigScope | None

    write_on_edit = _WritePolicy()
    """Write to the config file when updating a value. Kept on the scope."""
    create_file = _WritePolicy()
    """Create the config file when it doesn't exist. When False, confkit writes to the file only while it exists,
    checked on every write, and otherwise keeps changes and defaults in memory. Kept on the scope."""

    def __new__(mcs, name: str, bases: tuple[type, ...], namespace: dict[str, Any], **kwargs: Any) -> ConfigMeta:  # noqa: ANN401
        """Apply write-policy values from the class body through the scope rules, after the class exists."""
        policy = {key: namespace.pop(key) for key in _WRITE_POLICY if key in namespace}
        cls = super().__new__(mcs, name, bases, namespace, **kwargs)
        for key, value in policy.items():
            setattr(cls, key, value)
        return cls

    @property
    def scope(cls) -> ConfigScope:
        """The scope this class reads and writes through: its own, or the one it inherits."""
        if (scope := cls._scope) is None:
            msg = f"Config file is not set. Use `{cls.__name__}.set_file()` or the file class keyword."
            raise ValueError(msg)
        return scope

    @property
    def file_changed(cls) -> Subscribers[[tuple[SettingChange, ...]], object]:
        """Notified once per edit to this class's file, with every setting whose text changed."""
        return cls.scope.file_changed

    def _scope_owner(cls) -> type | None:
        """Return the nearest class, this one included, that has a scope of its own."""
        for klass in cls.__mro__:
            if vars(klass).get("_scope") is not None:
                return klass
        return None


class Config(Generic[VT], metaclass=ConfigMeta):
    """A descriptor for config values, preserving type information.

    the ValueType (VT) is the type you want the config value to be.
    """

    validate_types: ClassVar[bool] = True
    """Validate that the converter returns the same type as the default value. (not strict)"""
    optional: bool = False
    """If True, allows None as an extra type when validating types. (both instance and class variables.)"""

    _scope: ClassVar[ConfigScope | None] = None
    _write_on_edit_default: ClassVar[bool] = True
    _create_file_default: ClassVar[bool] = True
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

        Validate that the class has a scope, and read its file.
        """
        cls = self.__class__
        self.optional = optional or cls.optional # Be truthy when either one is true.

        if not self.optional and default is UNSET:
            msg = "Default value cannot be None when optional is False."
            raise InvalidDefaultError(msg)

        cls.scope.load()
        self._initialize_data_type(default)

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

        A subclass uses its parent's scope until ``file`` (or :meth:`set_file`) gives it one of its own.
        ``parser`` builds this class's parser, called once; it needs ``file``.
        ``write_on_edit`` and ``create_file`` follow the scope rules of :class:`ConfigMeta`;
        ``validate_types`` is per class and inherited.
        """
        super().__init_subclass__()
        if parser is not None and file is None:
            msg = f"{cls.__name__}: the parser keyword needs the file keyword."
            raise TypeError(msg)
        if file is not None:
            cls.set_file(file, parser=parser() if parser is not None else None)
        if write_on_edit is not None:
            cls.write_on_edit = write_on_edit
        if create_file is not None:
            cls.create_file = create_file
        if validate_types is not None:
            cls.validate_types = validate_types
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
        scope = type(self).scope
        scope.register(self)
        self._ensure_option()
        self._original_value = scope.parser.get(self._section, self._setting) or self._data_type.default
        self.private = f"_{self._section}_{self._setting}_{self.name}"

    def __get__(self, obj: object, obj_type: object) -> VT:
        """Get the value of the attribute."""
        # obj_type is the class in which the variable is defined
        # so it can be different than type of VT
        # but we don't need obj or it's type to get the value from config in our case.
        scope = type(self).scope
        scope.load()
        self._ensure_option()  # after a rebind, the new file may not hold this setting yet
        old = self._data_type.value
        if scope.refresh():
            self.on_file_change("get", old, self.convert(scope.parser.get(self._section, self._setting)))

        self.validate_strict_type()
        return self.__converted_value  # This is already used when checking type validation, so it's safe to return it.

    def __set__(self, obj: object, value: VT) -> None:
        """Set the value of the attribute."""
        scope = type(self).scope
        scope.load()
        if scope.refresh():
            self.on_file_change("set", self._data_type.value, value)

        self._data_type.value = value
        scope.set(self._section, self._setting, self._data_type)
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
        self.__config_value = cls.scope.parser.get(self._section, self._setting)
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
        """Set the parser for ALL descriptor instances (of this type/class). The next :meth:`set_file` keeps it."""
        if cls is Config:
            cls._warn_base_class_usage()
        cls._staged_parser = parser
        if vars(cls).get("_scope") is not None:
            cls.scope.use_parser(parser)

    @classmethod
    def set_file(cls, file: Path, parser: ConfkitParser | None = None) -> None:
        """Give this class and its subclasses a scope of their own: ``file``, a parser for it, and a watcher.

        The parser is ``parser`` when given, else one picked by the file's extension when first needed.
        A subclass that never calls ``set_file`` shares this scope.
        Binding the file this class already has keeps the scope as it is.
        Rebinding keeps the scope's settings, subscribers and write policy; a setting the new file lacks gets its
        default written there. A new scope starts from the write policy this class had.
        """
        if cls is Config:
            cls._warn_base_class_usage()
        if parser is None:
            parser = vars(cls).get("_staged_parser")
        if "_staged_parser" in vars(cls):
            del cls._staged_parser
        if (own := vars(cls).get("_scope")) is not None:
            own.rebind(file, parser)
            return
        scope = ConfigScope(file, parser, write_on_edit=cls.write_on_edit, create_file=cls.create_file)
        if (inherited := cls._scope) is not None:
            inherited.hand_over(scope, cls)
        cls._scope = scope

    @classmethod
    def validate_file(cls) -> None:
        """Validate the config file."""
        if cls._scope is None:
            msg = f"Config file is not set. use {cls.__name__}.set_file() to set it."
            raise ValueError(msg)

    @classmethod
    def validate_parser(cls) -> None:
        """Validate the config parser."""
        if cls._scope is None:
            msg = f"Config parser is not set. use {cls.__name__}.set_file() to set it."
            raise ValueError(msg)

    @classmethod
    def write(cls) -> None:
        """Write the config parser to the file. With ``create_file`` False, a missing file is left missing."""
        cls.scope.write()

    @classmethod
    def set(cls, section: str, setting: str, value: VT) -> Callable[[Callable[P, F]], Callable[P, F]]:
        """Set a config value using this descriptor."""

        def wrapper(func: Callable[P, F]) -> Callable[P, F]:
            @wraps(func)
            def inner(*args: P.args, **kwargs: P.kwargs) -> F:
                cls.scope.set(section, setting, value)
                return func(*args, **kwargs)

            return inner
        return wrapper


    @classmethod
    def with_setting(cls, setting: Config[OVT]) -> Callable[[Callable[P, F]], Callable[P, F]]:
        """Insert a config value into **kwargs to the wrapped method/function using this decorator."""
        def wrapper(func: Callable[P, F]) -> Callable[P, F]:
            @wraps(func)
            def inner(*args: P.args, **kwargs: P.kwargs) -> F:
                kwargs[setting.name] = setting.convert(cls.scope.parser.get(setting._section, setting._setting))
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
        if default is UNSET and not cls.scope.parser.has_option(section, setting):
            msg = f"Config value {section=} {setting=} is not set. and no default value is given."
            raise ValueError(msg)

        def wrapper(func: Callable[P, F]) -> Callable[P, F]:
            @wraps(func)
            def inner(*args: P.args, **kwargs: P.kwargs) -> F:
                if default is not UNSET:
                    cls._set_default(section, setting, default)
                kwargs[name] = cls.scope.parser.get(section, setting)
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

    def _ensure_option(self) -> None:
        """Ensure the option exists in the config file. Creates one if it doesn't exist."""
        scope = type(self).scope
        if not scope.parser.has_section(self._section):
            scope.parser.add_section(self._section)
        if not scope.parser.has_option(self._section, self._setting):
            scope.set(self._section, self._setting, self._data_type)

    @classmethod
    def _set_default(cls, section: str, setting: str, value: VT) -> None:
        if cls.scope.parser.get(section, setting, fallback=UNSET) is UNSET:
            cls.scope.set(section, setting, value)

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
