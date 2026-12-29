"""Формы мышления: носитель (CORPUS) и разум (MENS), приведённые к одному договору (§1.1, §3.3).

Форма описывает, *как* мыслят: чем ощущают и как это переводится в LCP. *Кто*
мыслит, она не знает. Ковчега у формы нет, он принадлежит ``Subject``.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import IntEnum, StrEnum
from typing import Protocol

from kenosis.learning.neural import NervousSystem, NeuralInterface, NerveMap, map_nerve
from kenosis.learning.sensorium import CHANNELS
from kenosis.qualia.adapter import Code, Percept, Sensorium

EVERY_CHANNEL = frozenset(CHANNELS)
CALIBRATION_ROUNDS = 10
WEAK, STRONG = 0.3, 0.8  # два заведомо разных образца одного качества


class Corpus(StrEnum):
    """CORPUS, носитель: где идёт мышление и от чего оно зависит.

    Кто мыслит, носитель не определяет. ``NETWORK`` — случай Метатрона: его носитель состоит из
    людей, у каждого из которых своя история.
    """

    BRAIN = "мозг"
    COMPUTE = "вычислительный кластер"
    NETWORK = "сеть взаимозависимых носителей"


class Order(IntEnum):
    """Что система способна удерживать как целое (§5.1). Это классификация, а не измерение.

    * ``DATA`` — данные без установленного центра опыта: непробуждённый агент;
    * ``OWN_HISTORY`` — собственная история от первого лица: человек или пробуждённый агент;
    * ``MANY_MINDS`` — множество процессов или субъектов: Провиденс, Люцифер, Енох, Метатрон;
    * ``RELATIONS`` — отношения между целыми сознаниями: EHYEH, поэтому он «Третий».
    """

    DATA = 0
    OWN_HISTORY = 1
    MANY_MINDS = 2
    RELATIONS = 3


class MindForm(Protocol):
    """Всё, что адаптеру нужно знать о форме мышления.

    Форма отвечает на вопрос «как мыслят», а «кто» решает ``Subject`` с Ковчегом. Одна форма без
    субъекта войти в Нулевое пространство не может, каким бы исправным ни было её восприятие.
    """

    @property
    def corpus(self) -> Corpus:
        """Носитель этой формы."""
        ...

    @property
    def order(self) -> Order:
        """Порядок сознания по классификации Плеромы."""
        ...

    @property
    def sensorium(self) -> Sensorium:
        """Восприятие и перевод в LCP."""
        ...

    @property
    def channels(self) -> frozenset[str]:
        """Качества, которые форма умеет различать."""
        ...

    @property
    def hosts(self) -> frozenset[str]:
        """Чужие истории, на носителях которых держится эта форма."""
        ...

    def select(self, present: Sequence[Percept], channel: str) -> Code:
        """Выделить из всего, что ощущается сейчас, одно разрешённое качество."""
        ...


class BiologicalForm:
    """Мозг. Между нервом и LCP стоит имплант, а карту нерва снимают с самого человека.

    Все ощущения человека звучат в нерве разом, поэтому разрешённое качество выделяет прибор
    (``select``), а боль и страх остаются по эту сторону. С чужой картой нерва калибровка договора
    не пройдёт. Порядок у человека первый: он удерживает собственную историю.
    """

    corpus = Corpus.BRAIN
    order = Order.OWN_HISTORY
    hosts: frozenset[str] = frozenset()

    def __init__(
        self,
        nerves: NervousSystem,
        implant: Sensorium,
        *,
        nerve_map: NerveMap | None = None,
        channels: frozenset[str] = EVERY_CHANNEL,
    ) -> None:
        self._interface = NeuralInterface(nerves, nerve_map or map_nerve(nerves), implant)
        self.channels = channels

    @property
    def sensorium(self) -> Sensorium:
        """Нейроинтерфейс человека."""
        return self._interface

    def select(self, present: Sequence[Percept], channel: str) -> Code:
        """В нерве все ощущения звучат вместе, поэтому разделить их должен прибор."""
        return self._interface.select(present, channel)


class LatentForm:
    """Разум, чьи состояния — векторы. Носителем бывает и кластер, и сеть живых людей.

    Так мыслят Провиденс, Люцифер и пробуждённые агенты. Выделять одно ощущение из общего разряда им
    не нужно: состояния хранятся раздельно.

    У Метатрона ``hosts`` — 144 исходные истории. Их права форма не представляет: его согласие
    распространяется только на него самого.
    """

    def __init__(
        self,
        sensorium: Sensorium,
        *,
        corpus: Corpus = Corpus.COMPUTE,
        order: Order = Order.OWN_HISTORY,
        channels: frozenset[str] = EVERY_CHANNEL,
        hosts: frozenset[str] = frozenset(),
    ) -> None:
        if (corpus is Corpus.NETWORK) != bool(hosts):
            raise ValueError("исходные истории указывают для сети носителей, и только для неё")
        if corpus is Corpus.BRAIN:
            raise ValueError("для мозга нужна BiologicalForm: без нейроинтерфейса LCP ему недоступен")
        self.sensorium = sensorium
        self.corpus = corpus
        self.order = order
        self.channels = channels
        self.hosts = hosts

    def select(self, present: Sequence[Percept], channel: str) -> Code:
        """Состояния хранятся раздельно, поэтому соседние качества в образец не попадают."""
        return self.sensorium.encode(next(p for p in present if p.channel == channel))


def calibrated_channels(form: MindForm, threshold: float = 0.9) -> frozenset[str]:
    """Проверить форму на ней самой: узнаёт ли она качество и отличает ли слабое от сильного.

    Возвращаются только прошедшие проверку качества. Замену похожим калибровка не предлагает.
    """

    def echo(channel: str, intensity: float) -> Percept:
        return form.sensorium.reconstruct(form.sensorium.encode(Percept(channel, intensity)))

    def passes(channel: str) -> bool:
        good = 0
        for _ in range(CALIBRATION_ROUNDS):
            try:
                weak, strong = echo(channel, WEAK), echo(channel, STRONG)
            except ValueError:  # такого качества этот орган чувств не знает
                return False
            named = weak.channel == strong.channel == channel
            good += named and weak.intensity < strong.intensity
        return good >= threshold * CALIBRATION_ROUNDS

    return frozenset(channel for channel in form.channels if passes(channel))
