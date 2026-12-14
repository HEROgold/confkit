"""A config scope: one file, its parser and watcher, its write policy, and the settings that use it."""
from __future__ import annotations

from typing import TYPE_CHECKING, Any

from confkit.event import SettingChange, Subscribers
from confkit.parsers import EnvParser, IniParser
from confkit.watcher import FileWatcher

if TYPE_CHECKING:
    from pathlib import Path

    from confkit.config import Config
    from confkit.parsers import ConfkitParser


def parser_for(file: Path) -> ConfkitParser:
    """Return a new parser for ``file``, picked by its extension."""
    match file.suffix.lower():
        case ".ini":
            return IniParser()
        case ".yaml" | ".yml" | ".json" | ".toml":
            from confkit.ext.parsers import MsgspecParser  # noqa: PLC0415  Only import if actually used.

            return MsgspecParser()
        case ".env":
            return EnvParser()
        case _:
            msg = f"Unsupported config file extension: {file.suffix.lower()}"
            raise ValueError(msg)


class ConfigScope:
    """One config file and everything confkit keeps for it.

    Every :class:`~confkit.config.Config` class bound to a scope reads and writes through it, so a file has one
    parser, one read, one watcher, one write policy and one :attr:`file_changed` event.
    """

    def __init__(
        self,
        file: Path,
        parser: ConfkitParser | None = None,
        *,
        write_on_edit: bool = True,
        create_file: bool = True,
    ) -> None:
        """Create a scope for ``file``. Without ``parser``, one is picked by the file's extension when first needed.

        Nothing is read or written until the scope is used.
        """
        self.file = file
        self.write_on_edit = write_on_edit
        """Write the file after every change."""
        self.create_file = create_file
        """Create the file when it doesn't exist. When False, write to it only while it exists."""
        self.file_changed: Subscribers[[tuple[SettingChange, ...]], object] = Subscribers()
        """Notified once per edit to the file, with every setting whose text changed."""
        self.watcher = FileWatcher(file)
        self._parser = parser
        self._read = False
        self._settings: list[Config[Any]] = []

    @property
    def parser(self) -> ConfkitParser:
        """The parser holding this file's settings in memory."""
        if self._parser is None:
            self._parser = parser_for(self.file)
        return self._parser

    def use_parser(self, parser: ConfkitParser) -> None:
        """Replace the parser; the file is read into it on next use."""
        self._parser = parser
        self._read = False

    def rebind(self, file: Path, parser: ConfkitParser | None = None) -> None:
        """Point this scope at ``file``. The same file without a new parser changes nothing.

        Settings, subscribers and write policy stay; the parser, read state and watcher start over.
        """
        if parser is None and file == self.file:
            return
        self.file = file
        self._parser = parser
        self._read = False
        self.watcher = FileWatcher(file)

    def load(self) -> None:
        """Read the file into the parser, once. Reading before writing keeps what is already in the file."""
        if self._read:
            return
        self.parser.read(self.file)
        self._read = True
        self.watcher.mark_seen()

    def set(self, section: str, setting: str, value: object) -> None:
        """Set a value in memory, and write the file when ``write_on_edit`` is on."""
        if not self.parser.has_section(section):
            self.parser.add_section(section)
        self.parser.set(section, setting, value)
        if self.write_on_edit:
            self.write()

    def write(self) -> None:
        """Write the parser to the file. With ``create_file`` off, a missing file stays missing."""
        if not self.create_file and not self.file.exists():
            return
        with self.file.open("w") as f:
            self.parser.write(f)
        self.watcher.mark_seen()

    def refresh(self) -> bool:
        """Re-read the file if someone else changed it, and notify :attr:`file_changed` of changed settings.

        Return whether the file had changed.
        """
        if not self.watcher.changed():
            return False
        settings = {(s._section, s._setting): s for s in self._settings}  # noqa: SLF001
        before = {key: self._text(*key) for key in settings}
        self.parser.read(self.file)
        self.watcher.mark_seen()
        changes = tuple(
            SettingChange(section, setting, before[section, setting], new)
            for section, setting in settings
            if (new := self._text(section, setting)) != before[section, setting]
        )
        if changes:
            self.file_changed.notify(changes)
        return True

    def register(self, setting: Config[Any]) -> None:
        """Add a setting, so :meth:`refresh` reports its changes."""
        self._settings.append(setting)

    def hand_over(self, to: ConfigScope, owner: type) -> None:
        """Move the settings declared through ``owner`` or its subclasses to ``to``, which ``owner`` now uses."""
        moving = [s for s in self._settings if isinstance(s, owner)]
        self._settings = [s for s in self._settings if not isinstance(s, owner)]
        to._settings.extend(moving)

    def _text(self, section: str, setting: str) -> str:
        return self.parser.get(section, setting, fallback="")


__all__ = ["ConfigScope", "parser_for"]
