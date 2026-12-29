"""Терминал: ввод строки и оформление последнего шага вывода. Журнал и расчёт ширины текстовые."""

from __future__ import annotations

import asyncio
import os
import re
import sys
from collections.abc import Awaitable, Callable

Ask = Callable[[], Awaitable[str | None]]  # следующая строка ввода, ``None`` в конце


async def keyboard() -> str | None:
    """Прочитать строку с клавиатуры. ``None``: ввод закончился."""
    try:
        return await asyncio.to_thread(input)
    except EOFError:
        return None


_LEVELS = {"INFO": "96", "WARN": "91", "WARNING": "91", "ERROR": "1;91", "CRITICAL": "1;97;41"}
_COLORS = {
    "92": "OPEN ACTIVE APPLIED PASS RECEIPTS_COMPLETE CONFIRMED INTACT STABLE",
    "91": "DENIED IN_DOUBT NOT_APPLIED FROZEN DEGRADED COLLAPSED FAILED IMPOSED",
    "93": "PARTIAL HOLD UNKNOWN EXPIRED NEGOTIATING CALIBRATING DRAINING ISOLATED CANCELLED REFER",
    "95": "PROTECT REVIEW_ONLY IN_USE",
    "96": "ADMITTED SYNAPSIS RECONSTRUCTION",
    "90": "NONE OFF DISABLED ENDED CLOSED INACTIVE",
}
_STATUS = {word: color for color, words in _COLORS.items() for word in words.split()}
_STATUS["NOT AUTHORIZED"] = "93"
_TOKEN = re.compile(r"\b(?:" + "|".join(_STATUS) + r"|[AGQ]-\d+|QX-\d+)\b")
_EVENT = re.compile(r"^(\s*)(\+\d{2,}:\d\d\.\d{3}\s+)?\[(INFO|WARN|WARNING|ERROR|CRITICAL)\](.*)$")
_FIELD = re.compile(r"^([A-Z][A-Z0-9 -]*?(?::|(?=  ))) {2,}(?=\S)")
_TITLE = ("QUALIA SESSION / ", "QUALIA EVENTS / ", "NODE REPORT / ", "SUPERVISOR / ", "NULL SPACE / ",
          "── ", "═══ ")


def _paint(text: str, style: str) -> str:
    return f"\033[{style}m{text}\033[0m" if text else ""


def _tokens(text: str) -> str:
    return _TOKEN.sub(lambda m: _paint(m[0], _STATUS.get(m[0], "94")), text)


def _line(line: str) -> str:
    if not line.strip() or ": «" in line:
        return line
    if line.startswith(_TITLE):
        return _paint(line, "1;96")
    if line.startswith(("FLN-", "ELAPSED / ", "COUNTERS / ")):
        return _paint(line, "90")
    if event := _EVENT.match(line):
        indent, stamp, level, message = event.groups()
        label = _paint(f"[{level}]", _LEVELS[level])
        body = _tokens(message) if level == "INFO" else _paint(message, "91")
        return indent + _paint(stamp or "", "90") + label + body
    if field := _FIELD.match(line):
        return _paint(field[0], "36") + _tokens(line[field.end():])
    return _tokens(line)


def colorize(text: str) -> str:
    """Раскрасить строку для терминала."""
    return "\n".join(_line(line) for line in text.split("\n"))


def _enable_ansi() -> bool:
    if sys.platform != "win32":
        return True
    import ctypes
    import msvcrt
    from ctypes import wintypes

    try:
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdout.fileno()))
        kernel = ctypes.windll.kernel32
        mode = wintypes.DWORD()
        if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel.SetConsoleMode(handle, mode.value | 0x0004))  # VT processing
    except (OSError, ValueError):
        return False


def terminal_writer(mode: str = "auto") -> Callable[[str], None]:
    """Явный выбор в CLI имеет приоритет над настройками окружения."""
    if mode == "never" or (mode == "auto" and (
        not sys.stdout.isatty() or os.getenv("NO_COLOR") or os.getenv("TERM") == "dumb"
    )):
        return print
    if not _enable_ansi() and mode != "always":
        return print

    def write(text: str) -> None:
        print(colorize(text))

    return write
