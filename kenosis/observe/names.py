"""Имена участников. По имени в ленте узнают говорящего, поэтому двойников быть не должно."""

from __future__ import annotations

from collections.abc import Iterable

NAMES = ("Альфа", "Бета")  # состав по умолчанию
ENVIRONMENT = "Среда"
# Пробел в имени участника запрещён, поэтому выдать себя за эти источники нельзя.
SOMEONE = "кто-то из вас"  # автор на Q-5
OUTSIDER = "Голос извне"  # человек за окном: не участник и не среда
COMMON = "Общий голос"  # тот, кто отвечает из общего контекста
OWN = " (это было с тобой)"  # так субъекту отвечает его собственный Ковчег


def new_name(raw: str, taken: Iterable[str]) -> str:
    """Проверить имя новичка. Занятые имена и имя среды не подходят."""
    name = raw.strip()
    if not name or len(name) > 40 or not all(c.isalnum() or c in "-_" for c in name):
        raise ValueError(f"Имя «{name}» не подходит: нужны буквы, цифры, дефис, до 40 знаков")
    if name.casefold() in {ENVIRONMENT.casefold(), *(other.casefold() for other in taken)}:
        raise ValueError(f"Имя «{name}» уже занято")
    return name


def distinct(names: Iterable[str]) -> list[str]:
    """Проверить весь состав сразу."""
    cast: list[str] = []
    for name in names:
        cast.append(new_name(name, cast))
    return cast
