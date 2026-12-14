"""Class-level settings (write_on_edit, validate_types) are inherited, not copied at subclass creation."""
from __future__ import annotations

from confkit.config import Config


def test_class_body_value_is_kept() -> None:
    class NoWrite(Config):
        write_on_edit = False
        validate_types = False

    assert NoWrite.write_on_edit is False
    assert NoWrite.validate_types is False


def test_child_follows_a_later_change_on_its_parent() -> None:
    class Parent(Config): ...

    class Child(Parent): ...

    Parent.write_on_edit = False
    assert Child.write_on_edit is False


def test_child_value_shadows_its_parent() -> None:
    class Parent(Config): ...

    class Child(Parent): ...

    Child.write_on_edit = True
    Parent.write_on_edit = False
    assert Child.write_on_edit is True

    del Child.write_on_edit
    assert Child.write_on_edit is False
