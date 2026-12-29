"""Общая мысль на Q-4: слова голосов становятся импульсами KOINONIA."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable

import numpy as np
from numpy.typing import NDArray

from kenosis.clocks import WorldTime
from kenosis.qualia.koinonia import Impulse, Koinonia

# Проектные числа. Открытость растёт с долей слов, подхваченных у других: выше
# примерно 1,3 общая мысль удерживает себя сама, и авторство теряется.
OPENNESS, ECHO, OVERWHELMED = 0.6, 1.5, 2.0
MOMENTS = 5  # сколько моментов мысли проходит за одно продолжение
WIDTH = 16


def _stems(text: str) -> frozenset[str]:
    words = re.findall(r"\w{4,}", text.lower().replace("ё", "е"))
    return frozenset(word[:5] for word in words)


def _direction(text: str) -> NDArray[np.float64]:
    """Свой вклад в общую мысль. Одинаковому тексту соответствует один и тот же."""
    seed = int.from_bytes(hashlib.sha256(text.encode()).digest()[:8], "big")
    return np.random.default_rng(seed).normal(size=WIDTH) * 0.35


class SharedThought:
    """Мысль одного договора. Помнит, чьи слова в ней уже есть.

    Связывает речь с моделью ``Koinonia``. Кто подхватывает слова других, тот шире открывается общей
    мысли, и его нить всё больше держится на чужом вкладе. ``margin`` показывает, сколько осталось
    до Q-5. Саму границу определяет модель, а не число слов.
    """

    def __init__(self, members: Iterable[str], time: WorldTime) -> None:
        self._koinonia = Koinonia(sorted(members), time, width=WIDTH)
        self._said: dict[str, set[str]] = {who: set() for who in self._koinonia.members}
        self.texts: list[str] = []  # всё сказанное по порядку, без имён

    @property
    def separable(self) -> bool:
        """Можно ли ещё сказать, кто продолжает мысль."""
        return self._koinonia.present.separable

    @property
    def margin(self) -> float:
        """Запас авторства у того, чей вклад различим хуже всех."""
        return min(self._koinonia.present.margin(name) for name in self._koinonia.members)

    async def extend(self, who: str, text: str) -> float:
        """Продолжить мысль. Чем больше чужих слов, тем шире открытость. Вернуть их долю."""
        self.texts.append(text)
        words = _stems(text)
        others = {stem for name, said in self._said.items() if name != who for stem in said}
        echo = len(words & others) / len(words) if words else 0.0
        self._said[who] |= words
        self._koinonia.respond(who, Impulse(_direction(text), OPENNESS + ECHO * echo))
        await self._advance(MOMENTS)
        return echo

    async def overwhelm(self) -> None:
        """Раскрыть всех общей мысли. Q-5 и здесь устанавливает сама модель."""
        for name in self._koinonia.members:
            self._koinonia.respond(name, Impulse(_direction(name), OVERWHELMED))
        await self._advance(200)

    async def _advance(self, moments: int) -> None:
        """Провести мысль через несколько моментов или до первого, где авторство неразличимо."""
        for _ in range(moments):
            await self._koinonia.advance()
            if not self.separable:
                return
