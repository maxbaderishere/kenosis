"""Серверы моделей на этом компьютере: их адреса и общая на всех видеокарта."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from threading import Lock
from urllib.parse import urlsplit

TIMEOUT = 180  # один ответ вместе с загрузкой модели в видеопамять
_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def on_this_computer(url: str) -> bool:
    """Запрос по этому адресу не выходит в сеть. Имя и IP сравниваются целиком, без DNS."""
    return urlsplit(url).hostname in _HOSTS


class GraphicsCard:
    """Сколько запросов сейчас ждут ответа от видеокарты.

    Субъекты думают одновременно, и запросы уходят сразу. По одному их считает сам сервер, поэтому
    ожидание включает и чужие ответы. Очереди здесь нет: растёт только терпение.
    """

    def __init__(self) -> None:
        self._lock = Lock()
        self._waiting = 0

    @contextmanager
    def patience(self) -> Iterator[float]:
        """Тайм-аут запроса в секундах: по одному ответу на него и на каждый, что пришёл раньше."""
        with self._lock:
            self._waiting += 1
            timeout = TIMEOUT * self._waiting
        try:
            yield timeout
        finally:
            with self._lock:
                self._waiting -= 1


GRAPHICS_CARD = GraphicsCard()
