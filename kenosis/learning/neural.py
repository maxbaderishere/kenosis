"""Прослойка между биологическим и искусственным разумом (§6.2).

Ощущение человека — это разряды нейронов, ощущение искусственного разума — вектор.
Нейроинтерфейс стоит между ними: читает нерв и говорит в формате LCP, слушает LCP и
стимулирует нерв. Для протокола он обычный ``Sensorium``, поэтому координатор не
знает, кто из участников человек.

У каждого человека свои нейроны, и что они значат, заранее неизвестно. Поэтому
карту нерва снимают с самого человека. С чужой картой интерфейс не работает, и
калибровка договора это обнаруживает.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import numpy as np
from numpy.typing import NDArray

from kenosis.learning.sensorium import CHANNELS
from kenosis.qualia.adapter import Code, Percept, Sensorium

Array = NDArray[np.float64]

NEURONS = 128
RESTING = 2.0  # среднее число разрядов в покое за время одного отсчёта
RESPONSE = 6.0  # средний прирост разрядов при ощущении полной силы


def _signal(percept: Percept) -> Array:
    signal = np.zeros(len(CHANNELS))
    signal[CHANNELS.index(percept.channel)] = percept.intensity
    return signal


def _recognise(signal: Array) -> Percept:
    kind = int(signal.argmax())
    return Percept(CHANNELS[kind], float(np.clip(signal[kind], 0.0, 1.0)))


class NervousSystem:
    """Нервная система одного человека. Прибору видны только разряды.

    На каждое ощущение отвечают все 128 нейронов, у каждого человека по-своему и каждый раз немного
    иначе. Поэтому прочесть нерв без личной карты нельзя. Обратный путь начинается со стимуляции, а
    что при этом почувствовать, решает сам нерв (``feel``).
    """

    def __init__(self, seed: int) -> None:
        self._rng = np.random.default_rng(seed)
        self._responses = RESPONSE * self._rng.gamma(1.0, size=(len(CHANNELS), NEURONS))
        self._reading = np.linalg.pinv(self._responses)

    def fire(self, percept: Percept) -> Array:
        """Ответить на ощущение. Одно и то же ощущение каждый раз звучит немного иначе."""
        return self.fire_together([percept])

    def fire_together(self, present: Sequence[Percept]) -> Array:
        """Ответить на всё, что человек ощущает сейчас. В нерве это один общий разряд."""
        signal = np.sum([_signal(percept) for percept in present], axis=0)
        return self._discharge(signal @ self._responses)

    def feel(self, stimulation: Array) -> Percept:
        """Почувствовать то, что вызвала в нерве стимуляция."""
        return _recognise((self._discharge(stimulation) - RESTING) @ self._reading)

    def _discharge(self, drive: Array) -> Array:
        rate = np.maximum(RESTING + drive, 0.0)
        return self._rng.poisson(rate).astype(np.float64)


@dataclass(frozen=True, slots=True)
class NerveMap:
    """Что прибор знает о нерве человека. Это личные данные, и в печать они не идут.

    ``resting`` — разряды в покое, ``responses`` — ответ нейронов на каждое качество, ``reading`` —
    обратный перевод из разрядов в качества.
    """

    resting: Array = field(repr=False)
    responses: Array = field(repr=False)
    reading: Array = field(repr=False)


def map_nerve(nerves: NervousSystem, *, trials: int = 600, seed: int = 0) -> NerveMap:
    """Снять карту: человек испытывает известные ощущения, прибор слушает разряды."""
    rng = np.random.default_rng(seed)
    shown = [
        Percept(CHANNELS[rng.integers(len(CHANNELS))], float(rng.uniform(0.15, 1.0)))
        for _ in range(trials)
    ]
    heard = np.array([nerves.fire(percept) for percept in shown])
    causes = np.array([[1.0, *_signal(percept)] for percept in shown])
    fitted = np.linalg.lstsq(causes, heard, rcond=None)[0]
    return NerveMap(fitted[0], fitted[1:], np.linalg.pinv(fitted[1:]))


class NeuralInterface:
    """Реализация ``Sensorium`` для человека: нерв с одной стороны, LCP с другой.

    Прибор читает разряды по карте (``encode``) и стимулирует нерв в ответ (``reconstruct``). Сам он
    ничего не переживает: это прослойка, а не третий участник, и Ковчега у неё нет.
    """

    def __init__(self, nerves: NervousSystem, nerve_map: NerveMap, lcp: Sensorium) -> None:
        self._nerves = nerves
        self._map = nerve_map
        self._lcp = lcp

    def encode(self, percept: Percept) -> Code:
        """Человек → LCP: прочесть разряды и пересказать их понятно для машины."""
        spikes = self._nerves.fire(percept)
        return self._lcp.encode(_recognise((spikes - self._map.resting) @ self._map.reading))

    def select(self, present: Sequence[Percept], channel: str) -> Code:
        """Выделить из живого фона одно разрешённое качество.

        Нерв отвечает сразу на холод, боль и страх. Прибор читает их все, но дальше
        уходит только ``channel``: остальное остаётся по эту сторону адаптера.
        Качеств, которых нет в карте нерва, прибор не слышит.
        """
        known = [percept for percept in present if percept.channel in CHANNELS]
        spikes = self._nerves.fire_together(known)
        heard = (spikes - self._map.resting) @ self._map.reading
        strength = float(np.clip(heard[CHANNELS.index(channel)], 0.0, 1.0))
        return self._lcp.encode(Percept(channel, strength))

    def reconstruct(self, code: Code) -> Percept:
        """LCP → человек: вызвать в нерве ответ. Что при этом ощутить, решает уже он."""
        return self._nerves.feel(_signal(self._lcp.reconstruct(code)) @ self._map.responses)

    def neutral(self, channel: str) -> Sequence[Percept]:
        """Образцы для калибровки. Их подбирает имплант."""
        return self._lcp.neutral(channel)
