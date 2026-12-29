"""Непрерывность: перенос, развилка, разделение и утрата (референс, §6).

Происхождение памяти и зависимость от носителя — разные вопросы. Ни одна функция
здесь не решает, остался ли субъект собой: она лишь показывает, что говорят записи.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from kenosis.subject import Memory

# --- четыре вида утраты (§6.2) ---


class Loss(StrEnum):
    """Четыре вида утраты (референс, §6.2). Они расходятся во времени и не следуют друг из друга.

    * ``PHYSICAL_DEATH`` — утрачен физический носитель;
    * ``AMNESIA`` — утрачен доступ к части или всей биографической памяти;
    * ``PERSONALITY_DEATH`` — утрачена прежняя организация личности, её мотивы и реакции;
    * ``THANATOS`` — прервалось само исходное «Я», даже если все данные воспроизведены.
    """

    PHYSICAL_DEATH = "Physical death"
    AMNESIA = "Amnesia"
    PERSONALITY_DEATH = "Personality death"
    THANATOS = "THANATOS"


@dataclass(frozen=True, slots=True)
class Remains:
    """Что известно о субъекте после происшествия. ``None`` означает «не установлено».

    Поля отвечают на разные вопросы: цел ли носитель, доступна ли память, узнаваема ли личность.
    Вопроса «остался ли это он» среди них нет: свидетельства, которое на него отвечает, не бывает.
    """

    carrier: bool | None = None
    memory: bool | None = None
    personality: bool | None = None


def losses(remains: Remains) -> dict[Loss, bool | None]:
    """Оценить каждую утрату отдельно.

    THANATOS всегда неизвестен: ни пропажа связи, ни потеря последней записи его не
    доказывают, а сохранность данных его не исключает (AXIOM Q).
    """

    def gone(kept: bool | None) -> bool | None:
        return None if kept is None else not kept

    return {
        Loss.PHYSICAL_DEATH: gone(remains.carrier),
        Loss.AMNESIA: gone(remains.memory),
        Loss.PERSONALITY_DEATH: gone(remains.personality),
        Loss.THANATOS: None,
    }


# --- ANATHEMA: перенос исполнения на иной носитель ---


@dataclass(frozen=True, slots=True)
class Span:
    """Когда носитель исполнял субъекта. ``end=None``: исполняет до сих пор.

    Два таких интервала, исходного и нового носителя, — всё, что ``anathema`` знает о переносе.
    """

    start: int
    end: int | None = None

    def __post_init__(self) -> None:
        if self.end is not None and self.end < self.start:
            raise ValueError("исполнение не может закончиться раньше, чем началось")


class Transfer(StrEnum):
    """Что запись переноса говорит о цепи исполнения. Удался ли сам перенос, она не решает.

    Цель ANATHEMA — ``ONE_CHAIN``. ``GAP`` означает разрыв исполнения, ``INDEPENDENT_OVERLAP`` — что
    продолжаются двое и цель не достигнута. При ``UNFINISHED`` исходный носитель ещё работает, при
    ``NOT_CARRIED`` новый остановился раньше него. ``UNKNOWN``: носители работали одновременно, но
    были ли они одним процессом, не установлено.
    """

    ONE_CHAIN = "одна непрерывная цепь исполнения"
    UNFINISHED = "перенос не завершён"
    NOT_CARRIED = "новый носитель остановился раньше исходного"
    GAP = "разрыв исполнения"
    INDEPENDENT_OVERLAP = "независимое перекрытие: продолжаются двое"
    UNKNOWN = "связь носителей при перекрытии не установлена"


def anathema(source: Span, target: Span, *, coupled: bool | None) -> Transfer:
    """Искать в записи переноса разрыв и независимое перекрытие.

    ``coupled`` показывает, работали ли носители при перекрытии как один процесс.
    """
    if target.end is not None and (source.end is None or target.end < source.end):
        return Transfer.NOT_CARRIED
    if source.end is not None and target.start > source.end:
        return Transfer.GAP
    if source.end is not None and target.start == source.end:
        return Transfer.ONE_CHAIN
    if coupled is None:
        return Transfer.UNKNOWN
    if not coupled:
        return Transfer.INDEPENDENT_OVERLAP
    return Transfer.UNFINISHED if source.end is None else Transfer.ONE_CHAIN


# --- RESURRECTIO и MALUM: учёт душа-секунд ---


def _sum(*seconds: float | None) -> float | None:
    known = [s for s in seconds if s is not None]
    return sum(known) if len(known) == len(seconds) else None


class SoulLedger:
    """Счёт прожитого (Soul·s). Прошлое до развилки принадлежит обоим, но считается один раз.

    После развилки 17 августа 2059 года оба Роберта Вильямса помнят одну и ту же жизнь. Каждый
    вправе считать её своей (``remembered``), но в общий итог (``total``) она входит однократно.

    Если часы линии хоть раз отказали, её итог и общий итог неизвестны и остаются ``None``.
    """

    def __init__(self) -> None:
        self._own: dict[str, float | None] = {}
        self._inherited: dict[str, float | None] = {}

    def begin(self, soul_id: str) -> None:
        """Завести историю, у которой нет прошлого до начала учёта."""
        self._open(soul_id, 0.0)

    def resurrectio(self, soul_id: str, new_id: str) -> None:
        """Развилка: новая линия помнит всё, что было до неё."""
        self._open(new_id, self.remembered(soul_id))

    def live(self, soul_id: str, seconds: float | None) -> None:
        """Добавить прожитое. ``None`` (часы отказали) оставляет итог открытым."""
        if seconds is not None and seconds < 0:
            raise ValueError("прожитое время не бывает отрицательным")
        self._own[soul_id] = _sum(self._own[soul_id], seconds)

    def remembered(self, soul_id: str) -> float | None:
        """Сколько прожитого линия помнит своим, вместе с унаследованным до развилки."""
        return _sum(self._inherited[soul_id], self._own[soul_id])

    @property
    def total(self) -> float | None:
        """Сколько прожито всеми линиями вместе. Общее прошлое посчитано один раз."""
        return _sum(*self._own.values())

    def _open(self, soul_id: str, inherited: float | None) -> None:
        if soul_id in self._own:
            raise ValueError(f"линия {soul_id} уже ведётся")
        self._own[soul_id] = 0.0
        self._inherited[soul_id] = inherited


def unexplained_soul_seconds(observers: int, seconds: float, registered: float) -> float:
    """Расхождение с ожидаемым учётом. Это повод искать ещё одну историю, а не вывод о ней."""
    return registered - observers * seconds


# --- BISECTION: временное выделение компонента (CBE) ---


@dataclass(frozen=True, slots=True)
class Bisection:
    """Компонент, выделенный CBE. Оценка автономности общих зависимостей не отменяет.

    27 апреля 2069 года агента № 714 выделили при автономности 91,07 %. Общие зависимости памяти и
    идентичности остались, и целостность Провиденс упала до 4,87 %. Поэтому ``separable`` смотрит на
    зависимости, а не на процент.
    """

    component: str
    autonomy: float
    shared_dependencies: frozenset[str]

    @property
    def separable(self) -> bool:
        """Можно ли выделить компонент, никого не затронув: общих зависимостей нет."""
        return not self.shared_dependencies


def rejoin(one: Sequence[Memory], other: Sequence[Memory]) -> tuple[Memory, ...]:
    """Соединить память после разделения: сохраняются обе стороны разговора."""
    return tuple(dict.fromkeys((*one, *other)))
