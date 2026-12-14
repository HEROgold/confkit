"""Basic example showing how to react when the configuration file is edited on disk, with Config.file_changed."""
from pathlib import Path

from confkit import Config
from confkit.event import SettingChange

# Set up the parser and file
Config.set_file(Path("config.ini"))

# Enable automatic writing when config values are changed (this is the default)
Config.write_on_edit = True


def print_changes(changes: tuple[SettingChange, ...]) -> None:
    for change in changes:
        print(f"[file_changed] {change.section}.{change.setting}: '{change.old}' -> '{change.new}'")
        if change.setting == "api_key":
            print("API key changed. Reconnecting to API...")


Config.file_changed.subscribe(print_changes)


class AppConfig:
    """Basic application configuration with various data types."""

    # Boolean configuration value
    debug = Config(False)

    # Integer configuration value
    port = Config(8080)

    # String configuration value
    host = Config("localhost")

    # Float configuration value
    timeout = Config(30.5)

    # Optional string (can be empty)
    api_key = Config("", optional=True)


if __name__ == "__main__":
    cfg = AppConfig()
    # Read values from config
    print(f"Debug mode: {cfg.debug}")
    print(f"Server port: {cfg.port}")
    print(f"Host: {cfg.host}")
    print(f"Timeout: {cfg.timeout}s")

    # Edit config.ini in an editor while this runs; the next read prints what changed.
    # confkit's own writes, like the two below, don't count as changes.
    cfg.debug = not cfg.debug
    cfg.api_key = "my-secret-api"
