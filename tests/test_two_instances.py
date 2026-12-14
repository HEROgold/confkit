from __future__ import annotations

import os
from pathlib import Path
from tempfile import TemporaryDirectory

from confkit.config import Config
from confkit.event import SettingChange
from confkit.parsers import IniParser


def test_two_instances_share_values_and_file_changed_notified() -> None:
    """Verify two instances of the same Config-backed class see the same values.

    Also assert that the scope's ``file_changed`` subscribers are notified when someone else edits the file.
    """
    with TemporaryDirectory() as tmpdir:
        config_file = Path(tmpdir) / "test.ini"

        parser = IniParser()
        # Use the global Config parser/file for tests (same pattern as other tests)
        Config.set_file(config_file, parser=parser)
        Config.write_on_edit = True

        # Initialize file with a section and default value
        parser.add_section("AppConfigLocal")
        parser.set("AppConfigLocal", "debug", "False")
        with config_file.open("w") as f:
            parser.write(f)

        events: list[tuple[SettingChange, ...]] = []
        Config.file_changed.subscribe(events.append)

        class AppConfigLocal:
            debug = Config(False)

        a1 = AppConfigLocal()
        a2 = AppConfigLocal()

        # initial value is False
        assert a1.debug is False
        assert a2.debug is False

        # change via instance a1; this writes to the backing file
        a1.debug = True

        # reading from a2 should reflect the updated value
        assert a2.debug is True

        # confkit's own write is not a change on disk; an edit by someone else is
        assert events == []
        config_file.write_text("[AppConfigLocal]\ndebug = False\n")
        stat = config_file.stat()
        os.utime(config_file, (stat.st_atime, stat.st_mtime + 5))
        assert a2.debug is False
        assert events == [(SettingChange("AppConfigLocal", "debug", "True", "False"),)]
        Config.file_changed.unsubscribe(events.append)
