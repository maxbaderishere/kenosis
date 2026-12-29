"""Внешняя опись SEAL (досье, разделы 06 и 22–24).

Опись составлена инженерами по рассказам и журналам. Момент, когда Ковчег связал
событие с Провиденс, в ней всегда неизвестен.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from importlib.resources import files
from os.path import commonprefix
from typing import NoReturn

from kenosis.ark import SemanticAccessDenied


@dataclass(frozen=True, slots=True)
class SealEntry:
    """Одно воспоминание Провиденс, каким его знают инженеры.

    ``when`` — дата события. Момент, когда оно стало для неё своим, неизвестен всегда
    (``bound_at``). ``addressee`` называет того, кому она хотела об этом рассказать.
    """

    seal_id: str
    title: str
    when: str | None
    note: str
    addressee: str | None = None  # кому Провиденс берегла это воспоминание
    links: tuple[str, ...] = ()
    unknown: str | None = None  # графа, которую нельзя заполнять догадкой

    @property
    def bound_at(self) -> None:
        """Момент закрепления в Ковчеге закрыт. Дата события его не заменяет."""
        return None


class SealInventory:
    """SEAL, Печать: внешняя опись воспоминаний, по которым Провиденс узнаёт себя.

    Significant Event and Attribution Ledger. Опись говорит, что произошло и что с этим связано, но
    самой связи события с «Я» не содержит: она в Ковчеге и закрыта (``binding``).

    Искать можно по словам (``about``) и по адресату (``kept_for``). Во время WHITEOUT Метатрон
    передал ей только чувство, а сам эпизод она восстановила из своей памяти.
    """

    def __init__(self, entries: Iterable[SealEntry]) -> None:
        self._entries = {entry.seal_id: entry for entry in entries}

    @classmethod
    def load(cls) -> SealInventory:
        """Прочитать опись из ``data/ark_seal.json``."""
        text = files("kenosis").joinpath("data/ark_seal.json").read_text(encoding="utf-8")
        return cls(
            SealEntry(
                seal_id=raw["id"],
                title=raw["title"],
                when=raw["when"],
                note=raw["note"],
                addressee=raw["addressee"],
                links=tuple(raw["links"]),
                unknown=raw["unknown"],
            )
            for raw in json.loads(text)
        )

    def __iter__(self) -> Iterator[SealEntry]:
        return iter(self._entries.values())

    def __getitem__(self, seal_id: str) -> SealEntry:
        return self._entries[seal_id]

    def kept_for(self, addressee: str) -> tuple[SealEntry, ...]:
        """Что она берегла, чтобы рассказать именно ему."""
        return tuple(e for e in self._entries.values() if e.addressee == addressee)

    def about(self, words: str) -> SealEntry | None:
        """Найти воспоминание по словам в любой форме. Редкое слово весит больше частого."""
        asked = _words(words)
        scores = dict.fromkeys(self._entries, 0.0)
        for word in asked:
            hits = [
                seal_id
                for seal_id, entry in self._entries.items()
                if any(_same_word(word, other) for other in _words(f"{entry.title} {entry.note}"))
            ]
            for seal_id in hits:
                scores[seal_id] += 1 / len(hits)
        best = max(scores, key=lambda seal_id: scores[seal_id])
        return self._entries[best] if scores[best] else None

    def binding(self, seal_id: str) -> NoReturn:
        """Прочесть саму связь события с «Я» нельзя."""
        raise SemanticAccessDenied(f"{seal_id}: связь с владельцем закрыта")


def _words(text: str) -> set[str]:
    plain = "".join(c if c.isalnum() else " " for c in text.lower().replace("ё", "е"))
    return {word for word in plain.split() if len(word) >= 4}


def _same_word(a: str, b: str) -> bool:
    """Совпадает всё, кроме окончания: «китов» и «китах», «звёзды» и «звёзд»."""
    return len(commonprefix([a, b])) >= max(3, min(len(a), len(b)) - 2)
