# Glossary

**Setting.** One `Config` descriptor on a class, stored as one option in one section of a file.

**Scope.** One config file and everything confkit keeps for it: the parser, the watcher, whether the file was read, the settings stored in it, the `file_changed` subscribers and the write policy. In code it is a `ConfigScope`. A class gets a scope from the `file` keyword or `set_file`. Subclasses without their own file share it.

**Scope owner.** The class that bound the file. Only the owner can change the scope's write policy.

**Binding.** Giving a class its scope, with the `file` class keyword or `set_file`. Binding a class that already owns a scope to a new file is a rebind: the file, parser and read state reset, and the settings, subscribers and write policy stay.

**Write policy.** `write_on_edit` (write the file on every set) and `create_file` (create the file if it is missing). One per scope.

**Setting change.** A `SettingChange`: one setting whose text in the file differs after confkit re-read a file that changed on disk. The scope sends all of them together to `file_changed`.
