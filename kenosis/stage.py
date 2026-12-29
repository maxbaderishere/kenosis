"""Куда рассказывать о происходящем. Одна сцена вывода для сценариев, сеансов и приложения."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import TYPE_CHECKING, Literal

from kenosis.errors import Level
from kenosis.qualia.audit import explain
from kenosis.qualia.journal import ActRecord

if TYPE_CHECKING:
    from kenosis.monitor import Monitor


class Stage:
    """Куда рассказывать о происходящем. Тесты подставляют список вместо печати.

    Беседа и всё остальное — разные ленты. Если место для вывода одно, их разделяет
    пустая строка. ``speak`` печатает беседу, по умолчанию так же, как остальное.
    """

    guided = False  # показывает ли место вывода команды ведущего само

    def __init__(self, write: Callable[[str], None] = print,
                 speak: Callable[[str], None] | None = None) -> None:
        self._print = write
        self._speak = speak or write
        self._heard: bool | None = None  # была ли последняя строка репликой

    def _write(self, text: str) -> None:
        self._switch(speech=False)
        self._print(text)

    def _switch(self, *, speech: bool) -> None:
        if self._heard is not None and self._heard != speech:
            self._print("")
        self._heard = speech

    def line(self, text: str) -> None:
        """Строка без отступа."""
        self._write(text)

    def banner(self, title: str) -> None:
        """Заголовок раздела."""
        self._write(f"\n═══ {title} ═══")

    def scene(self, title: str) -> None:
        """Заголовок эпизода."""
        self._write(f"\n── {title} ──")

    def note(self, text: str) -> None:
        """Пояснение с отступом."""
        self._write(f"  {text}")

    def log(self, level: Literal["INFO", "WARN", "ERROR", "CRITICAL"] | Level, text: str) -> None:
        """Техническая строка с уровнем."""
        self.note(f"[{level}]   {text}")

    def status(self, text: str) -> None:
        """Состояние, которое важно видеть всегда. В обычном выводе это просто строка."""
        self.note(text)

    def refuse(self, text: str) -> None:
        """Команда ведущего не выполнена. Окно показывает это поверх лент."""
        self.note(text)

    def speech(self, who: str, text: str) -> None:
        """Реплика живой беседы. С техническим журналом она не смешивается (§13.5)."""
        self._switch(speech=True)
        self._speak(f"  {who}: {text}")

    def offer(self, commands: Iterable[str]) -> None:
        """Подсказать команды текущего сеанса. Обычному выводу подсказки не нужны."""

    def monitor(self, source: Monitor) -> None:
        """Подключить показания текущего сеанса. Обычному выводу приборы не нужны."""

    def say(self, who: str, text: str) -> None:
        """Реплика внутри сценария, в кавычках. Живую беседу ведёт ``speech``."""
        self._write(f"  {who}: «{text}»")

    def rows(self, rows: Iterable[tuple[object, ...]]) -> None:
        """Выровненная таблица."""
        listed = [[str(cell) for cell in row] for row in rows]
        widths = [max(map(len, column)) for column in zip(*listed, strict=True)]
        for row in listed:
            cells = "   ".join(c.ljust(w) for c, w in zip(row, widths, strict=True))
            self._write(f"  {cells.rstrip()}")

    def audit(self, record: ActRecord) -> None:
        """Исход акта и всё, что о нём можно установить по журналу."""
        self.note(f"Исход {record.outcome}. Что можно установить по журналу:")
        self.rows(("  •", f"[{f.standing}]", f.text) for f in explain(record))
