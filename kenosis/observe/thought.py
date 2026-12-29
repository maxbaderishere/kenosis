"""Общая мысль на Q-4: пережитое голосами становится импульсами KOINONIA."""

from __future__ import annotations

import hashlib
from collections import deque
from collections.abc import Mapping
from math import sqrt

import numpy as np
from numpy.typing import NDArray

from kenosis.clocks import WorldTime
from kenosis.personality import MEMORY_LIMIT, Personality, Recollection
from kenosis.qualia.koinonia import Impulse, Koinonia
from kenosis.words import same_word, words

# Проектные числа, измерения в SPEC.md §3.9. Открытость растёт с близостью личностей. Выше 1 общая
# мысль удерживает себя сама, и авторство теряется.
OPENNESS, CLOSENESS, OVERWHELMED = 0.6, 0.6, 2.0
STRENGTH = 0.1  # слабый вклад: запас авторства зависит от открытости, а не от случайного направления
INTERESTS = 1 / 4  # какую часть близости отнимают совсем разные приоритеты
FADING = 0.5  # во сколько раз слабеет близость остальных от мысли не об общем
MOMENTS = 5  # сколько моментов мысли проходит за одно продолжение
WIDTH = 16


class Experience:
    """Что голос вносит в общую мысль: личность и эпизоды, прожитые вместе с другими на Q-3.

    У всех, кто прожил эпизод, ключ записи один, поэтому общее прошлое узнаётся без сравнения слов.
    Эпизодов, как и воспоминаний, не больше ``MEMORY_LIMIT``. Личность они не меняют.
    """

    def __init__(self, personality: Personality) -> None:
        self.personality = personality
        self._episodes: deque[Recollection] = deque(maxlen=MEMORY_LIMIT)

    def live(self, episode: Recollection) -> None:
        """Запомнить эпизод, который подтвердила своя квитанция."""
        self._episodes.append(episode)

    @property
    def memories(self) -> tuple[Recollection, ...]:
        """Всё, на что может опереться мысль: воспоминания личности, затем эпизоды."""
        return *self.personality.memories, *self._episodes

    @property
    def keys(self) -> frozenset[str]:
        """Ключи всех воспоминаний."""
        return frozenset(memory.key for memory in self.memories)

    def recalled(self, text: str) -> frozenset[str]:
        """О каких своих воспоминаниях говорит текст. Бессмыслица не говорит ни о каких."""
        said = words(text)
        return frozenset(memory.key for memory in self.memories if _mentions(said, memory.text))

    def contribution(self, recalled: frozenset[str]) -> NDArray[np.float64]:
        """Свой вклад: характер, приоритеты по их долям и то, о чём голос сейчас вспоминает."""
        own = _axis(f"core/{self.personality.core.name}")
        for name, share in self.personality.priorities.shares.items():
            own = own + share * _axis(f"priority/{name}")
        for key in sorted(recalled):
            own = own + _axis(f"memory/{key}") / len(recalled)
        return own * (STRENGTH / float(np.linalg.norm(own)))


def closeness(one: Experience, other: Experience) -> float:
    """Насколько близки двое, от 0 до 1: доля общих воспоминаний с поправкой на приоритеты.

    Без общего прошлого близости нет, даже если приоритеты одинаковы. Разные приоритеты её уменьшают.
    Если у кого-то их нет, сравнивать нечего и поправки нет.
    """
    every = one.keys | other.keys
    common = len(one.keys & other.keys) / len(every) if every else 0.0
    mine, theirs = one.personality.priorities.shares, other.personality.priorities.shares
    if not mine or not theirs:
        return common
    apart = sum(abs(mine.get(name, 0.0) - theirs.get(name, 0.0)) for name in sorted({*mine, *theirs})) / 2
    return common * (1 - INTERESTS * apart)


class SharedThought:
    """Мысль одного договора. Помнит, о чём в ней уже вспоминали.

    Связывает речь с моделью ``Koinonia``. Голос открывается общей мысли, когда говорит об общем
    прошлом, о котором уже вспомнил кто-то другой, и тем шире, чем ближе их личности. Сами слова не
    сближают: мысль не об общем, в том числе бессмыслица, наоборот, разводит всех. ``margin`` показывает,
    сколько осталось до Q-5. Саму границу определяет модель.
    """

    def __init__(self, members: Mapping[str, Experience], time: WorldTime) -> None:
        self._members = {who: members[who] for who in sorted(members)}
        self._koinonia = Koinonia(tuple(self._members), time, width=WIDTH)
        self._recalled: dict[str, set[str]] = {who: set() for who in self._members}
        self._own: dict[str, NDArray[np.float64]] = {}  # вклады тех, кто уже держит мысль
        self._close: dict[str, float] = {}  # и насколько каждый из них открылся другим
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
        """Продолжить мысль. Вернуть близость к тому, чьё воспоминание голос узнал и продолжил."""
        self.texts.append(text)
        speaker = self._members[who]
        recalled = speaker.recalled(text)
        close = max((closeness(speaker, other) for name, other in self._members.items()
                     if name != who and recalled & other.keys
                     and self._recalled[name] & speaker.keys), default=0.0)
        self._recalled[who] |= recalled
        if not close:
            self._close = {name: value * FADING for name, value in self._close.items()}
        self._own[who], self._close[who] = speaker.contribution(recalled), close
        # Koinonia делит услышанное на весь состав. Поправка возвращает двоим часть того, что отняли
        # молчащие, иначе при третьем они не сблизились бы.
        silence = sqrt(len(self._members) / max(2, len(self._own)))
        for name, own in self._own.items():
            openness = (OPENNESS + CLOSENESS * self._close[name]) * silence
            self._koinonia.respond(name, Impulse(own, openness))
        await self._advance(MOMENTS)
        return close

    async def overwhelm(self) -> None:
        """Раскрыть всех общей мысли. Q-5 и здесь устанавливает сама модель."""
        for who, one in self._members.items():
            self._koinonia.respond(who, Impulse(one.contribution(frozenset()), OVERWHELMED))
        await self._advance(200)

    async def _advance(self, moments: int) -> None:
        """Провести мысль через несколько моментов или до первого, где авторство неразличимо."""
        for _ in range(moments):
            await self._koinonia.advance()
            if not self.separable:
                return


def _mentions(said: set[str], memory: str) -> bool:
    """Узнаётся ли воспоминание: два его слова и не меньше трети. Одно совпадение бывает случайным."""
    known = words(memory)
    hits = sum(any(same_word(word, other) for other in said) for word in known)
    return hits > 0 and hits >= min(2, len(known)) and 3 * hits >= len(known)


def _axis(label: str) -> NDArray[np.float64]:
    """Постоянное направление одной черты или записи."""
    seed = int.from_bytes(hashlib.sha256(label.encode()).digest()[:8], "big")
    axis = np.random.default_rng(seed).normal(size=WIDTH)
    return axis / float(np.linalg.norm(axis))
