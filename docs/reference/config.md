---
title: Config Descriptor
---

# Config Descriptor

This section provides curated guidance around the core `Config` descriptor and its decorators. For full auto-generated API documentation see the pdoc pages linked via the `pdoc:` references below.

## Core Class

- [Config](/confkit/api/confkit.html#Config) – Descriptor managing reading/writing typed values.

## Lifecycle / Initialization Helpers

- [Config.set_file](/confkit/api/confkit.html#Config.set_file) – Pass `parser=` to choose the parser yourself; without it, confkit picks one by the file's extension.
- [Config.write](/confkit/api/confkit.html#Config.write)

## Runtime Flags

- [Config.validate_types](/confkit/api/confkit.html#Config.validate_types)
- [Config.write_on_edit](/confkit/api/confkit.html#Config.write_on_edit)
- [Config.create_file](/confkit/api/confkit.html#Config.create_file) – Set to `False` to make the file optional: confkit never creates it, and writes to it only while it exists.

## Scopes

Declare a scope in its class statement:

```python
from pathlib import Path
from typing import TypeVar

from confkit import Config

T = TypeVar("T")

class AppConfig(Config[T], file=Path("app.ini")): ...
class OptionalConfig(Config[T], file=Path("extra.ini"), create_file=False): ...
```

The keywords are `file`, `parser` (a class or function that builds the parser; it needs `file`), `write_on_edit`, `create_file` and `validate_types`. A class without `file` only sets the settings its subclasses inherit. `AppConfig.set_file(path)` does the same as the `file` keyword after the class exists.

`file` (or `set_file`) gives a class a scope, a [ConfigScope](/confkit/api/confkit.html#ConfigScope) that holds the file, one parser for it, a watcher, the scope's settings and its write policy. `AppConfig.scope` returns it, and raises `ValueError` while no class above has a file. Every subclass that doesn't call `set_file` itself shares that scope, including its parser, so all of them read and write one copy of the file. A subclass that calls `set_file` gets a scope of its own, starting from its parent's write policy, and takes the settings it declared with it.

`write_on_edit` and `create_file` belong to the scope, because one file has one write policy. Set them on the class that owns the file. Setting them on a class that shares another class's scope raises `AttributeError`. On a class without a file they set the default for the scopes created below it.

## File changes

When the file changes on disk, confkit re-reads it the next time a setting of that scope is read or set, and notifies [Config.file_changed](/confkit/api/confkit.html#Config.file_changed) once with every setting whose text changed. confkit's own writes don't count as changes.

```python
from confkit.event import SettingChange

def reconnect(changes: tuple[SettingChange, ...]) -> None:
    for change in changes:
        print(f"{change.section}.{change.setting}: {change.old!r} -> {change.new!r}")

AppConfig.file_changed.subscribe(reconnect)
```

`change.old` and `change.new` are the text in the file. `change.old_value` and `change.new_value` convert that text with the setting's type, and do so only when read, so a value that doesn't convert raises only in the subscriber that asks for it.

`file_changed` is a `Subscribers`, confkit's implementation of the `Event` protocol in `confkit.event`. Subscribers run during the read or set that noticed the change, so an exception from one propagates from that read or set.

## Decorators

- [Config.set](/confkit/api/confkit.html#Config.set) – Always set a value before calling a function.
- [Config.default](/confkit/api/confkit.html#Config.default) – Set only when unset.
- [Config.with_setting](/confkit/api/confkit.html#Config.with_setting) – Inject an existing descriptor value as a kwarg.
- [Config.with_kwarg](/confkit/api/confkit.html#Config.with_kwarg) – (Named `with_kwarg` in code; often described as `with_kwarg`) inject by section/setting with optional rename & default.

## Internal Validation (Selected)

- [Config.validate_file](/confkit/api/confkit.html#Config.validate_file)
- [Config.validate_parser](/confkit/api/confkit.html#Config.validate_parser)
- [Config.validate_strict_type](/confkit/api/confkit.html#Config.validate_strict_type)

> Tip: Use the decorators for imperative flows and prefer descriptor attributes for normal configuration access.
>
## Class vs Instance Access

Reading configuration values works the same whether you access a `Config` descriptor from the class or from an instance, but setting behaves differently and is important to understand:

- Reading: You may read values using either the class or an instance.
  - Example: `AppConfig.debug` and `AppConfig().debug` will both return the current value.
- Setting: To write a value back through the `Config` descriptor you must assign on an *instance*.
  - Example: `cfg = AppConfig(); cfg.debug = True` will persist the descriptor.
  - Assigning to `AppConfig.debug = True` (class-level assignment) does not go through the instance write-path and therefore will not behave like an instance write, overriding the entire descriptor.

If you need class-level assignment semantics (so that `AppConfig.debug = True` updates configuration), use the provided metaclass `ConfigContainerMeta`. This metaclass adjusts container behavior so class access can be used for setting values. See `tests/test_metaclass.py` for a concrete example of using `ConfigContainerMeta` in the test-suite.
