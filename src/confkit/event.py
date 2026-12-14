"""Events: consumers subscribe to an event and are called with its arguments when it is notified."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Generic, ParamSpec, Protocol, TypeVar

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

P = ParamSpec("P")
Return = TypeVar("Return")


class Event(Protocol[P, Return]):
    """An event protocol that allows subscribing and unsubscribing to events."""

    def subscribe(self, consumer: Callable[P, Return]) -> None:
        """Subscribe a consumer to the event."""

    def unsubscribe(self, consumer: Callable[P, Return]) -> None:
        """Unsubscribe a consumer from the event."""

    def notify(self, *args: P.args, **kwargs: P.kwargs) -> Iterable[Return]:
        """Notify all subscribed consumers of the event."""
        ...


@dataclass
class Subscribers(Generic[P, Return]):
    """An :class:`Event` that calls its consumers in the order they subscribed."""

    _consumers: list[Callable[P, Return]] = field(default_factory=list, init=False)

    def subscribe(self, consumer: Callable[P, Return]) -> None:
        """Subscribe ``consumer``. A consumer that is already subscribed is still called once."""
        if consumer not in self._consumers:
            self._consumers.append(consumer)

    def unsubscribe(self, consumer: Callable[P, Return]) -> None:
        """Unsubscribe ``consumer``. Nothing happens when it isn't subscribed."""
        if consumer in self._consumers:
            self._consumers.remove(consumer)

    def notify(self, *args: P.args, **kwargs: P.kwargs) -> list[Return]:
        """Call every consumer with the arguments, and return their results in order.

        All consumers have run when this returns. An exception from a consumer stops the rest and propagates.
        """
        return [consumer(*args, **kwargs) for consumer in tuple(self._consumers)]


@dataclass(frozen=True)
class SettingChange:
    """A setting whose text in the config file changed, as ``old`` and ``new`` text."""

    section: str
    setting: str
    old: str
    new: str


__all__ = ["Event", "SettingChange", "Subscribers"]
