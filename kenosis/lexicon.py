"""Словарь Плеромы: имена и расшифровки из §10–11 технического референса."""

from __future__ import annotations

import json
from dataclasses import dataclass
from importlib.resources import files


@dataclass(frozen=True, slots=True)
class Term:
    """Одно имя из словаря Плеромы: термин, его расшифровка и смысл.

    Расшифровка бывает не утверждена, тогда ``expansion`` равна ``None``. У одного имени может быть
    несколько записей: у QUALIA их три, и ни одна не отменяет другую.
    """

    name: str
    expansion: str | None  # None: буквенная расшифровка не утверждена
    meaning: str

    def __str__(self) -> str:
        return f"{self.name}\n    {self.expansion or 'буквенная расшифровка не утверждена'}\n    {self.meaning}"


def load_lexicon() -> tuple[Term, ...]:
    """Прочитать весь словарь из ``data/lexicon.json`` в порядке файла."""
    text = files("kenosis").joinpath("data/lexicon.json").read_text(encoding="utf-8")
    return tuple(Term(raw["name"], raw["expansion"], raw["meaning"]) for raw in json.loads(text))


def look_up(words: str) -> tuple[Term, ...]:
    """Найти термины по части имени. У одного имени бывает несколько расшифровок."""
    wanted = words.casefold()
    return tuple(term for term in load_lexicon() if wanted in term.name.casefold())
