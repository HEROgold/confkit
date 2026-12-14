"""A file watcher that tells whether a file changed since it was last seen."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from typing_extensions import deprecated

if TYPE_CHECKING:
    from pathlib import Path


@dataclass
class FileWatcher:
    """Compares a file's modification time with the one recorded by :meth:`mark_seen`.

    A missing file is unchanged. A file that appears after being missing counts as changed.
    """

    filepath: Path
    last_modified: float | None = field(default=None, init=False)

    def changed(self) -> bool:
        """Whether the file changed since :meth:`mark_seen`. Records nothing."""
        current = self._modified()
        return current is not None and current != self.last_modified

    def mark_seen(self) -> None:
        """Record the file as it is now, so only later changes count."""
        self.last_modified = self._modified()

    @deprecated("Use changed() to check and mark_seen() to record.")
    def has_changed(self) -> bool:
        """Check whether the file changed since the last check, and record it as seen."""
        result = self.changed()
        self.mark_seen()
        return result

    def _modified(self) -> float | None:
        if not self.filepath.exists():
            return None
        return self.filepath.stat().st_mtime
