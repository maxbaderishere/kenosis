"""KOINONIA: одна незавершённая мысль, которую удерживают несколько субъектов (§5.3, §7).

Здесь никто не думает первым. Мысль существует моментами. Внутри момента все
видят одно и то же её состояние и одновременно на него отвечают, а новое
состояние вычисляется сразу для всех. Кто успел ответить раньше, значения не
имеет, и медленный участник никого не задерживает: пока он думает, действует
его предыдущий импульс.

Модель — связанная рекуррентная сеть. Нить участника ``i``::

    x_i(t+1) = tanh(own_i + g_i · mean_j(M_ij · x_j(t)))

``own_i`` — то, что субъект вносит от себя, ``g_i`` — его открытость общей
мысли, ``M_ij`` — перевод из внутреннего пространства ``j`` в пространство ``i``.
Вместе с состоянием точно вычисляются производные каждой нити по вкладу каждого
участника. Из них следует, чья это мысль и можно ли ещё это сказать.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from kenosis.clocks import WorldTime

Array = NDArray[np.float64]

MOMENT_MS = 100
SEPARABLE_MARGIN = 0.05  # проектный порог: настолько свой вклад должен перевешивать чужой


@dataclass(frozen=True, slots=True)
class Impulse:
    """Ответ субъекта на текущий момент мысли.

    ``own`` — что он вносит от себя, ``openness`` — насколько он открыт общей мысли.
    """

    own: Array
    openness: float


@dataclass(frozen=True, slots=True)
class Moment:
    """Неизменяемый срез общей мысли, одинаковый для всех участников.

    ``strands`` — нить каждого участника. ``authorship`` показывает, из чьих вкладов она сложилась:
    доли по каждой нити вместе дают единицу.
    """

    index: int
    strands: Mapping[str, Array]
    authorship: Mapping[str, Mapping[str, float]]  # чья нить → чей вклад → доля

    def margin(self, who: str) -> float:
        """Насколько свой вклад субъекта в его нить больше самого сильного чужого."""
        shares = self.authorship[who]
        return shares[who] - max(share for name, share in shares.items() if name != who)

    @property
    def separable(self) -> bool:
        """Можно ли для каждой нити сказать, кто её продолжает. Если нет, это Q-5."""
        return all(self.margin(who) >= SEPARABLE_MARGIN for who in self.strands)

    @property
    def intensity(self) -> float:
        """Средняя сила нитей. Около нуля мысль угасла."""
        return float(np.mean([np.linalg.norm(x) for x in self.strands.values()]))


class Koinonia:
    """Общее поле одной мысли, которую удерживают несколько субъектов.

    KOINONIA — «общение, причастность»: область совместного переживания участников SYNAPSIS. Сама по
    себе она ещё не субъект.

    Каждый отвечает на момент (``respond``) в своём темпе, а ``advance`` переводит всех в следующий
    сразу. Пока вклады различимы, это Q-4. Первый момент, где чья-то нить держится на чужом вкладе
    почти так же, как на своём, — это Q-5 (``Moment.separable``).

    Поле живёт само. ``leave`` убирает вклад участника, но не его след: при достаточной открытости
    мысль продолжается, когда не осталось никого. На этом построен эпизод SYZYGIA. Устойчивость сети
    — не доказательство, что в ней появился кто-то ещё.
    """

    def __init__(
        self, members: Sequence[str], time: WorldTime, *, width: int = 16, seed: int = 0
    ) -> None:
        self.members = tuple(members)
        self._time = time
        self._width = width
        rng = np.random.default_rng(seed)
        count = len(self.members)
        # У каждого свой базис: одинаковые числа у разных субъектов значат разное.
        bases = [np.linalg.qr(rng.normal(size=(width, width)))[0] for _ in self.members]
        self._translate = np.array([[a.T @ b for b in bases] for a in bases])
        self._own = np.zeros((count, width))
        self._openness = np.zeros(count)
        self._x = np.zeros((count, width))
        self._sensitivity = np.zeros((count, count, width, width))
        self._absent: set[str] = set()
        self._changed = asyncio.Condition()
        self.present = self._freeze(0)

    @property
    def held_by(self) -> frozenset[str]:
        """Кто ещё вносит своё в эту мысль."""
        return frozenset(self.members) - self._absent

    def respond(self, who: str, impulse: Impulse) -> None:
        """Ответить на момент. Ответ войдёт в следующий вместе с ответами остальных."""
        if who in self._absent:
            return
        i = self.members.index(who)
        self._own[i] = impulse.own
        self._openness[i] = impulse.openness

    def leave(self, who: str) -> None:
        """Перестать вносить своё. Нить, которую удерживали и другие, остаётся в поле."""
        self._absent.add(who)
        self._own[self.members.index(who)] = 0.0

    async def next_moment(self, after: int) -> Moment:
        """Дождаться момента с номером больше ``after``."""
        async with self._changed:
            await self._changed.wait_for(lambda: self.present.index > after)
            return self.present

    async def live(self) -> None:
        """Поле живёт в собственной задаче и не проверяет, остался ли в нём кто-нибудь."""
        while True:
            await self._time.sleep(MOMENT_MS)
            await self.advance()

    async def advance(self) -> None:
        """Перейти к следующему моменту: все нити обновляются из одного прошлого."""
        count = len(self.members)
        gains = self._openness[:, None] / count
        heard = np.einsum("ijab,jb->ia", self._translate, self._x)
        x = np.tanh(self._own + gains * heard)
        slope = 1.0 - x**2
        carried = np.einsum("ikab,kjbc->ijac", self._translate, self._sensitivity)
        direct = np.eye(count)[:, :, None, None] * np.eye(self._width)
        self._sensitivity = slope[:, None, :, None] * (
            direct + gains[:, :, None, None] * carried
        )
        self._x = x
        async with self._changed:
            self.present = self._freeze(self.present.index + 1)
            self._changed.notify_all()

    def _freeze(self, index: int) -> Moment:
        weight = np.linalg.norm(self._sensitivity, axis=(2, 3))
        total = weight.sum(axis=1, keepdims=True)
        # До первого ответа мысли нет, и нить условно принадлежит своему участнику.
        shares = np.where(total > 0, weight / np.where(total > 0, total, 1), np.eye(len(weight)))
        strands = {}
        for who, x in zip(self.members, self._x, strict=True):
            strands[who] = x.copy()
            strands[who].setflags(write=False)
        return Moment(
            index,
            strands,
            {
                who: dict(zip(self.members, map(float, row), strict=True))
                for who, row in zip(self.members, shares, strict=True)
            },
        )


# Как субъект отвечает на увиденный момент мысли.
Respond = Callable[[Moment], Awaitable[Impulse]]


async def take_part(koinonia: Koinonia, who: str, respond: Respond) -> None:
    """Участвовать в мысли в собственном темпе, пока субъект не выйдет.

    Каждый участник исполняет этот цикл в своей задаче. Очереди ходов нет.
    """
    moment = koinonia.present
    while who in koinonia.held_by:
        koinonia.respond(who, await respond(moment))
        moment = await koinonia.next_moment(moment.index)


@dataclass(frozen=True, slots=True)
class Mind:
    """Участник совместной мысли: что он в ней удерживает и как открывается ей.

    ``self_attention`` показывает, насколько предметом его внимания становится сам
    акт совместного удержания. Чем сильнее уже звучит общая мысль, тем шире он ей
    открывается. При нуле открытость постоянна.
    """

    who: str
    holds: Array
    time: WorldTime
    openness: float = 0.6
    self_attention: float = 0.0
    tempo_ms: int = 30

    async def respond(self, moment: Moment) -> Impulse:
        """Ответить на момент: внести своё и открыться тем шире, чем сильнее общая мысль."""
        await self.time.sleep(self.tempo_ms)
        others = [x for name, x in moment.strands.items() if name != self.who]
        # Сила общей мысли, 0…1: среднее по модулю значение чужих нитей.
        resonance = float(np.mean(np.abs(others)))
        return Impulse(self.holds, self.openness + self.self_attention * resonance)


def find_deadlock(waits_for: Mapping[str, str]) -> tuple[str, ...]:
    """QX-009: найти круг, в котором каждый ждёт, пока закончит другой."""
    for start in waits_for:
        path = [start]
        while (following := waits_for.get(path[-1])) is not None:
            if following in path:
                return tuple(path[path.index(following) :])
            path.append(following)
    return ()
