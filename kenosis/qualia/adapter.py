"""Адаптер субъекта и канал связи с ним (§2.2, §6).

Адаптер исполняется рядом с субъектом в собственных задачах. Координатор может
перестать ждать, перезапуститься или пропасть: на начатый акт и на право
субъекта остановиться это не влияет.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

from kenosis.clocks import SubjectiveClock, WorldTime
from kenosis.errors import NothingToShare
from kenosis.qualia.realm import Realm, wait_first
from kenosis.qualia.terms import Act, ActKey, Consent, GrantKey, Mode, Receipt, ReceiptStatus, Terms
from kenosis.subject import Experience, Memory, Phenomenon, Subject

Code = NDArray[np.float32]

COMMON_PRESENT_MS = 1_000


@dataclass(frozen=True, slots=True)
class Percept:
    """Ощущение: качество и сила, обычно от 0 до 1. Причины и чужого имени в нём нет."""

    channel: str
    intensity: float


class Sensorium(Protocol):
    """Система восприятия субъекта вместе с её переводчиком в формат LCP.

    Через этот интерфейс протокол видит любое тело: обученную сеть, человека с нейроинтерфейсом или
    идеальный переводчик из тестов. Кто за ним стоит, координатор не знает.

    Холод у двух субъектов — разные внутренние состояния, поэтому сравнивать их коды напрямую
    нельзя. Совместимость каждой пары проверяет калибровка договора.
    """

    def encode(self, percept: Percept) -> Code:
        """Перевести ощущение в LCP. Для незнакомого качества — ``ValueError``."""
        ...

    def reconstruct(self, code: Code) -> Percept:
        """Воссоздать ощущение из LCP в собственном восприятии и узнать его."""
        ...

    def neutral(self, channel: str) -> Sequence[Percept]:
        """Нейтральные образцы того же рода для калибровки, вперемешку."""
        ...


class PlainSensorium:
    """Идеальный переводчик без обучения. Нужен там, где проверяется сам протокол."""

    _channels: list[str] = []  # общий словарь всех экземпляров

    def encode(self, percept: Percept) -> Code:
        """Записать номер качества в общем словаре и силу."""
        if percept.channel not in self._channels:
            self._channels.append(percept.channel)
        return np.array([self._channels.index(percept.channel), percept.intensity], np.float32)

    def reconstruct(self, code: Code) -> Percept:
        """Прочитать качество и силу без потерь."""
        return Percept(self._channels[int(code[0])], round(float(code[1]), 4))

    def neutral(self, channel: str) -> Sequence[Percept]:
        """Два образца того же качества, слабый и сильный."""
        return [Percept(channel, 0.3), Percept(channel, 0.7)]


@dataclass(frozen=True, slots=True)
class _Feeling:
    """Ощущение, которое длится сейчас. ``until=None``: пока его не отпустят."""

    percept: Percept = field(repr=False)
    duration_ms: int
    until: int | None = None


@dataclass(frozen=True, slots=True)
class Sample:
    """Образец ощущения в пути. Содержимое не попадает ни в журнал, ни в трассировку.

    ``code`` — представление в формате LCP. Он снят с одного живого ощущения для одного акта и для
    повтора не хранится.
    """

    code: Code = field(repr=False)
    duration_ms: int
    scale: str  # в какой калибровке измерена сила чувства


class SubjectAdapter:
    """Сторона субъекта в протоколе QUALIA.

    Координатор обращается к субъекту только через адаптер. Здесь принимаются решения, которых никто
    не примет за него: согласиться (``consider``), быть готовым (``ready``), остановиться (``halt``,
    ``stop``).

    Ощущение попадает сюда двумя путями. ``feel`` проживает его сразу, как личный акт. ``hold``
    держит его открытым, чтобы прожить один раз вместе с остальными. Разделить можно только то, что
    длится сейчас.

    Участие в акте идёт в собственной задаче адаптера. Если координатор перестал ждать или
    перезапустился, начатое не прерывается. Повторная доставка того же ключа возвращает прежний акт:
    пережить одно событие дважды адаптер не даст, даже если координатор ошибётся (I5).
    """

    def __init__(
        self,
        subject: Subject,
        time: WorldTime,
        realm: Realm,
        *,
        clock: SubjectiveClock = SubjectiveClock(),
        sensorium: Sensorium | None = None,
        deliberation_ms: int = 200,
        scale: str = "common",
    ) -> None:
        self.subject = subject
        self.sensorium: Sensorium = sensorium or PlainSensorium()
        self.deliberation_ms = deliberation_ms
        self.crash_before_record = False  # сбой между применением и записью (§6.4)
        self._time = time
        self._realm = realm
        self._clock = clock
        self._scale = scale
        self._current: dict[str, _Feeling] = {}
        self._received: dict[ActKey, tuple[float, str]] = {}
        self._running: dict[ActKey, asyncio.Task[Receipt]] = {}
        self._receipts: dict[ActKey, Receipt] = {}
        self._halts: dict[GrantKey, asyncio.Event] = {}
        self._stopped = False
        self._local_acts = 0

    @property
    def who(self) -> str:
        """Чья это сторона протокола."""
        return self.subject.soul_id

    # --- решение субъекта ---

    async def consider(self, terms: Terms) -> Consent | None:
        """Обдумать договор в собственном темпе. ``None`` — отказ."""
        await self._time.sleep(self.deliberation_ms)
        if self._stopped or not self.subject.policy(terms):
            return None
        return Consent(self.who, terms.digest)

    async def ready(self, terms: Terms) -> bool:
        """Готов ли субъект к следующему акту: договор им не остановлен."""
        return not self._halt_of(terms.key).is_set()

    # --- собственное ощущение ---

    def hold(self, channel: str, intensity: float, duration_ms: int = 2_000) -> None:
        """Держать ощущение открытым для договора: рука ещё в воде."""
        self._current[channel] = _Feeling(Percept(channel, intensity), duration_ms)

    def release(self, channel: str) -> None:
        """Перестать удерживать ощущение: рука вынута из воды."""
        self._current.pop(channel, None)

    def feel(self, channel: str, intensity: float, duration_ms: int = 2_000) -> ActKey:
        """Пережить самому, без всякого протокола. Возвращает ключ своего акта.

        Когда ощущение закончится, разделить его уже нельзя: запоздалое
        воспроизведение не заменяет совместного настоящего.
        """
        percept = Percept(channel, intensity)
        self._current[channel] = _Feeling(percept, duration_ms, self._time.now + duration_ms)
        self._local_acts += 1
        key = ActKey(f"local/{self.who}", 1, f"L-{self._local_acts}")
        self._live(key, self.who, frozenset({self.who}), percept, Phenomenon())
        return key

    def holds(self, channel: str) -> bool:
        """Длится ли это ощущение сейчас."""
        feeling = self._current.get(channel)
        return feeling is not None and (feeling.until is None or self._time.now < feeling.until)

    def present(self) -> list[Percept]:
        """Всё, что субъект ощущает в эту минуту."""
        return [f.percept for channel, f in self._current.items() if self.holds(channel)]

    def capture(self, channel: str) -> Sample:
        """Снять образец с живого ощущения. Угасшее завершается ``NothingToShare``."""
        if not self.holds(channel):
            raise NothingToShare(f"{self.who} сейчас не испытывает {channel}", audience=[self.who])
        feeling = self._current[channel]
        return Sample(self._select(feeling.percept), feeling.duration_ms, self._scale)

    def _select(self, percept: Percept) -> Code:
        """Выделить разрешённое качество до перевода в общий формат."""
        return self.sensorium.encode(percept)

    def gain_over(self, parent: ActKey, channel: str) -> float | None:
        """Во сколько раз своё чувство сильнее полученного. ``None``: сравнить нельзя."""
        if parent not in self._received or not self.holds(channel):
            return None
        received, scale = self._received[parent]
        if scale != self._scale or received <= 0:
            return None
        return self._current[channel].percept.intensity / received

    # --- участие в акте ---

    def begin(self, act: Act, sample: Sample) -> asyncio.Task[Receipt]:
        """Начать участие. Повторная доставка возвращает тот же акт, а не новый опыт."""
        task = self._running.get(act.key)
        if task is None:
            task = asyncio.create_task(self._take_part(act, sample))
            self._running[act.key] = task
        return task

    def status(self, act: ActKey, grant: GrantKey) -> Receipt:
        """Ответить о судьбе акта, ничего не предъявляя заново."""
        if act in self._receipts:
            return self._receipts[act]
        if act not in self._running and self._halt_of(grant).is_set():
            return Receipt(self.who, ReceiptStatus.NOT_APPLIED)
        return Receipt(self.who, ReceiptStatus.UNKNOWN)

    def halt(self, grant: GrantKey) -> None:
        """Остановить участие в одном договоре. Действует и посреди акта."""
        self._halt_of(grant).set()

    def stop(self) -> None:
        """Остановиться самому, не спрашивая координатора и не дожидаясь связи."""
        self._stopped = True
        for event in self._halts.values():
            event.set()

    async def _take_part(self, act: Act, sample: Sample) -> Receipt:
        halt = self._halt_of(act.grant)
        if act.mode is Mode.SYNAPSIS:
            phenomenon = await self._realm.join(act, self.who, halt, COMMON_PRESENT_MS)
        else:
            blocked = halt.is_set() or not self._realm.can_begin(act, self.who)
            phenomenon = None if blocked else Phenomenon()
        if phenomenon is None:
            # Остановился сам, нет среды или связи с ней — акта точно не было. Не дождался
            # других — утверждать нечего.
            certain = halt.is_set() or not self._realm.can_begin(act, self.who)
            status = ReceiptStatus.NOT_APPLIED if certain else ReceiptStatus.UNKNOWN
            return self._record(act.key, Receipt(self.who, status))

        percept = self.sensorium.reconstruct(sample.code)
        if act.shown_as is not None and self.who != act.source and percept.channel == act.channel:
            percept = Percept(act.shown_as, percept.intensity)
        self._received[act.key] = (percept.intensity, sample.scale)
        self._live(act.key, act.source, act.participants, percept, phenomenon)
        started = self._time.now
        await wait_first(self._time, sample.duration_ms, halt)
        if self.crash_before_record:
            return Receipt(self.who, ReceiptStatus.UNKNOWN)
        felt = self._clock.felt(self._time.now - started)
        return self._record(act.key, Receipt(self.who, ReceiptStatus.APPLIED, felt))

    def _live(
        self,
        key: ActKey,
        source: str,
        participants: frozenset[str],
        percept: Percept,
        phenomenon: Phenomenon,
    ) -> None:
        if source == self.who:
            self.subject.ark.own(key)
        self.subject.live_through(
            Experience(key, percept.channel, phenomenon, self._time.now),
            Memory(key, self.who, source, participants, percept.channel, percept.intensity),
        )

    def _record(self, key: ActKey, receipt: Receipt) -> Receipt:
        self._receipts[key] = receipt
        return receipt

    def _halt_of(self, grant: GrantKey) -> asyncio.Event:
        event = self._halts.setdefault(grant, asyncio.Event())
        if self._stopped:
            event.set()
        return event


class Link:
    """Сеть между координатором и адаптером: задержка, обрыв, потеря квитанций.

    Обрыв связи не говорит, был ли акт. Образец мог дойти, а ответ — потеряться, поэтому отсутствие
    ответа возвращается как ``None``, а не как отказ. ``down`` рвёт связь целиком, ``lose_receipts``
    теряет только квитанции.
    """

    def __init__(self, adapter: SubjectAdapter, time: WorldTime, latency_ms: int = 20) -> None:
        self.adapter = adapter
        self.latency_ms = latency_ms
        self.down = False
        self.lose_receipts = False
        self._time = time

    async def deliver(self, act: Act, sample: Sample) -> Receipt | None:
        """Доставить допуск и дождаться квитанции. ``None`` — ответа нет."""
        if not await self._travel():
            return None
        # shield: если координатор устанет ждать, акт у субъекта не прервётся.
        receipt = await asyncio.shield(self.adapter.begin(act, sample))
        return receipt if await self._travel() and not self.lose_receipts else None

    async def status(self, act: ActKey, grant: GrantKey) -> Receipt | None:
        """Спросить о судьбе акта. ``None``: связи нет, исход остаётся неизвестным."""
        if not await self._travel():
            return None
        receipt = self.adapter.status(act, grant)
        return receipt if await self._travel() else None

    async def halt(self, grant: GrantKey) -> None:
        """Передать остановку. При обрыве она не дойдёт, но субъект может остановиться сам."""
        if await self._travel():
            self.adapter.halt(grant)

    async def _travel(self) -> bool:
        await self._time.sleep(self.latency_ms)
        return not self.down
