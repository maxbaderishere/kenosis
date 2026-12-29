"""Городские службы Провиденс. Каждая получает только свою таблицу наблюдений."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
from numpy.typing import ArrayLike, NDArray

Table = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class ServiceReply:
    """Ответ службы: одно число и что оно означает."""

    name: str
    metric: str
    value: int | float


@dataclass(frozen=True, slots=True)
class Service:
    """Городская служба: узкая задача и собственная таблица наблюдений.

    Служба считает и не осознаёт. Чужих данных она не видит, поэтому конфликта двух обязательств в
    одиночку заметить не может. Служба, интерфейс и субъект — разные единицы учёта: SOPHIA отвечает
    за образование, но это не отдельное «я».
    """

    name: str
    domain: str
    columns: tuple[str, ...]
    metric: str
    calculate: Callable[[Table], int | float]

    def respond(self, data: ArrayLike) -> ServiceReply:
        """Проверить таблицу и рассчитать показатель службы."""
        rows = np.asarray(data, dtype=np.float64)
        if rows.shape == (0,):
            rows = rows.reshape(0, len(self.columns))
        if rows.ndim != 2 or rows.shape[1] != len(self.columns):
            raise ValueError(f"{self.name} ожидает столбцы {', '.join(self.columns)}")
        if not np.isfinite(rows).all() or (rows < 0).any():
            raise ValueError(f"{self.name} принимает только конечные неотрицательные числа")
        return ServiceReply(self.name, self.metric, self.calculate(rows))


def _weights(rows: Table) -> Table:
    weights = rows[:, 1]
    if not weights.any():
        raise ValueError("нужен хотя бы один положительный вес")
    return weights


def _sophia(rows: Table) -> float:
    return float(np.average(rows[:, 0], weights=_weights(rows)))


def _raphael(rows: Table) -> int:
    if (rows != np.floor(rows)).any():
        raise ValueError("число заявок и мест должно быть целым")
    requests, capacity = rows.T
    return int(np.maximum(requests - capacity, 0).sum())


def _hermes(rows: Table) -> int:
    distance, speed, minutes = rows.T
    if (speed == 0).any():
        raise ValueError("скорость должна быть положительной")
    return int(np.count_nonzero(60 * distance <= speed * minutes))


def _demeter(rows: Table) -> float:
    stock, delivery, demand = rows.T
    return float(np.maximum(demand - stock - delivery, 0).sum())


def _vesta(rows: Table) -> int:
    if (rows != np.floor(rows)).any() or (rows[:, 0] == 0).any():
        raise ValueError("нужны целые числа мест и непустые семьи")
    # Самой маленькой семье отдаём первую подходящую квартиру.
    families, homes = np.sort(rows, axis=0).T
    housed = 0
    for capacity in homes:
        if families[housed] <= capacity:
            housed += 1
    return housed


def _themis(rows: Table) -> float:
    weights = _weights(rows)
    order = np.argsort(rows[:, 0])
    cumulative = np.cumsum(weights[order])
    middle = np.searchsorted(cumulative, cumulative[-1] / 2)
    return float(rows[order[middle], 0])


def _eros(rows: Table) -> float:
    norms = np.linalg.norm(rows, axis=0)
    if (norms == 0).any():
        raise ValueError("для сравнения нужны два ненулевых профиля")
    left, right = (rows / norms).T
    return float(np.clip(left @ right, 0, 1))


def _chronos(rows: Table) -> int:
    starts, ends = rows.T
    if (starts >= ends).any():
        raise ValueError("поездка должна закончиться после начала")
    # В момент начала новой поездки завершившиеся машины уже доступны.
    starts = np.sort(starts)
    finished = np.searchsorted(np.sort(ends), starts, side="right")
    active = np.arange(1, len(starts) + 1) - finished
    return int(active.max(initial=0))


SERVICES = (
    Service("SOPHIA", "Образование", ("балл", "вес"), "Средний балл с учётом весов", _sophia),
    Service("RAPHAEL", "Медицина", ("заявки", "места"), "Заявок на перевозку", _raphael),
    Service("HERMES", "Логистика", ("км", "км/ч", "минут до срока"), "Машин в пределах срока", _hermes),
    Service("DEMETER", "Продовольствие", ("запас", "поставка", "спрос"), "Не хватает, кг", _demeter),
    Service("VESTA", "Жильё", ("размер семьи", "места"), "Семей с жильём", _vesta),
    Service("THEMIS", "Разрешение споров", ("сумма", "вес"), "Взвешенная медиана сумм", _themis),
    Service("EROS", "Отношения", ("оценка А", "оценка Б"), "Сходство интересов", _eros),
    Service("CHRONOS", "Распределение времени", ("начало", "конец"), "Машин на пике", _chronos),
)
