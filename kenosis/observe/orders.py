"""Команда голоса: слово со знаком ``/`` вместо реплики."""

from __future__ import annotations

import re

LEAVE = ("/уйти", "/выйти")
CREATE, CHANGE, DISSOLVE = "/создать", "/изменить", "/убрать"
# Отвечая по-английски, модель переводит и команду, хотя ей показали русскую.
_ENGLISH = {
    "/leave": LEAVE[0], "/exit": LEAVE[0], "/create": CREATE, "/change": CHANGE, "/remove": DISSOLVE,
    "/propose": "/предложить", "/agree": "/согласен", "/decline": "/отказ", "/share": "/разделить",
    "/withdraw": "/отозвать", "/inside": "/внутри", "/together": "/вместе", "/apart": "/порознь",
    "/ask": "/спросить", "/open": "/вскрыть", "/witness": "/свидетельствовать", "/retreat": "/отступить",
}  # fmt: skip


def parse(reply: str) -> tuple[str, str]:
    """Отделить команду от остального. Обычная реплика команды не содержит."""
    word, _, rest = reply.strip().strip("`").strip().partition(" ")
    word = word.lower().rstrip(".,!:;")
    return _ENGLISH.get(word, word), rest.strip()


def named(rest: str) -> tuple[str, str]:
    """Разобрать «имя: вид». Без вида вторая часть пуста."""
    name, *look = re.split(r":" if ":" in rest else r"\s+[—–-]\s+", rest, maxsplit=1)
    return name.strip(), look[0].strip() if look else ""
