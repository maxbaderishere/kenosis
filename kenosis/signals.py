"""Независимые подписки: новый слушатель не вытесняет прежнего."""

from __future__ import annotations

from collections.abc import Callable
from typing import Generic, TypeVar

T = TypeVar("T")


class Signal(Generic[T]):
    """Сообщает о событии всем подписчикам в порядке подписки.

    Так журналы, ведущий и окно следят за сценой и протоколом, не зная друг о друге. Подписчики
    вызываются сразу, внутри того же неделимого изменения, поэтому ``await`` в них невозможен.
    """

    def __init__(self) -> None:
        self._listeners: list[Callable[[T], None]] = []

    def subscribe(self, listener: Callable[[T], None]) -> None:
        """Добавить слушателя. Прежние остаются."""
        self._listeners.append(listener)

    def emit(self, value: T) -> None:
        """Сообщить всем. Подписавшийся во время рассылки услышит только следующее событие."""
        for listener in tuple(self._listeners):
            listener(value)
