---
title: Multiple Instances Behavior
---

# Multiple Instances Behavior

- **Test reference:** `tests/test_two_instances.py` — verifies that two instances of the same `Config`-container class observe the same values and that the scope's `file_changed` subscribers are notified when someone else edits the backing file. confkit's own writes don't count as changes.
- **Singleton-like behavior:** When multiple instances are created from the same config-container class, they share the underlying parser and descriptor state. Mutating a value through one instance (or via the descriptor) is observable from the other instance; this is effectively a shared/singleton configuration surface backed by a single parser.
- **Scope-level events:** `file_changed` belongs to the scope, not to an instance. Every instance of every class using that file shares one set of subscribers, notified once per edit to the file.
- **Practical implication:** Treat config-container classes as views over a shared configuration store. Writes performed on any instance or via the descriptor update the shared parser and (when enabled) persist to the configured file.
