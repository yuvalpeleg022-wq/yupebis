"""Minimal synchronous event bus used to decouple gameplay systems."""
from __future__ import annotations

from collections import defaultdict
from typing import Callable


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[Callable]] = defaultdict(list)
        self.history: list[tuple[float, str, dict]] = []   # for tests / debugging
        self.clock = lambda: 0.0

    def on(self, name: str, fn: Callable) -> None:
        self._subs[name].append(fn)

    def off(self, name: str, fn: Callable) -> None:
        if fn in self._subs.get(name, []):
            self._subs[name].remove(fn)

    def emit(self, name: str, **kw) -> None:
        self.history.append((self.clock(), name, kw))
        if len(self.history) > 2000:
            del self.history[:1000]
        for fn in list(self._subs.get(name, [])):
            fn(**kw)
        for fn in list(self._subs.get("*", [])):
            fn(name=name, **kw)
