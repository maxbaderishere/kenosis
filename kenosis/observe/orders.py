"""Команда голоса: слово со знаком ``/`` вместо реплики."""

from __future__ import annotations

import re

LEAVE = ("/уйти", "/выйти")
CREATE, CHANGE, DISSOLVE = "/создать", "/изменить", "/убрать"


def parse(reply: str) -> tuple[str, str]:
    """Отделить команду от остального. Обычная реплика команды не содержит."""
    word, _, rest = reply.strip().strip("`").strip().partition(" ")
    return word.lower().rstrip(".,!:;"), rest.strip()


def named(rest: str) -> tuple[str, str]:
    """Разобрать «имя: вид». Без вида вторая часть пуста."""
    name, *look = re.split(r":" if ":" in rest else r"\s+[—–-]\s+", rest, maxsplit=1)
    return name.strip(), look[0].strip() if look else ""
