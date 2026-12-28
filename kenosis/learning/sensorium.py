"""Восприятие субъектов и обученный перевод между ними (§4, §6.2).

У каждого субъекта своя сеть восприятия со своей размерностью и своим обучением.
Холод у Габриэла и холод у Провиденс — разные векторы в несопоставимых
пространствах. Адаптеры учатся переводить их через общий формат LCP. До обучения
перевод не работает, и калибровка протокола это обнаруживает.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache, partial

import numpy as np
import torch
from torch import Tensor, nn

from kenosis.learning.cache import trained
from kenosis.qualia.adapter import Code, Percept

CHANNELS = (
    "thermal.cold.right_hand",
    "thermal.warm.right_hand",
    "tactile.pressure",
    "pain.sharp",
    "auditory.surf",
    "smell.salt",
    "affect.sadness",
    "affect.joy",
    "affect.fear",
    "affect.anxiety",
    "affect.longing",
    "attention.thought",
)
SHARED_WIDTH = 16
NOISE = 0.03


def _stimuli(count: int, rng: torch.Generator) -> tuple[Tensor, Tensor, Tensor]:
    """Случайные ощущения: вход рецепторов, номер качества и сила."""
    kind = torch.randint(len(CHANNELS), (count,), generator=rng)
    strength = 0.15 + 0.85 * torch.rand(count, generator=rng)
    signal = nn.functional.one_hot(kind, len(CHANNELS)).float() * strength[:, None]
    return signal + NOISE * torch.randn(signal.shape, generator=rng), kind, strength


class _Perception(nn.Module):
    """Личное восприятие: рецепторы → внутреннее состояние → узнавание."""

    def __init__(self, width: int, activation: type[nn.Module]) -> None:
        super().__init__()
        self.sense = nn.Sequential(
            nn.Linear(len(CHANNELS), width), activation(), nn.Linear(width, width), nn.Tanh()
        )
        self.name = nn.Linear(width, len(CHANNELS))
        self.strength = nn.Linear(width, 1)

    def loss(self, state: Tensor, kind: Tensor, strength: Tensor) -> Tensor:
        named = nn.functional.cross_entropy(self.name(state), kind)
        return named + 4 * nn.functional.mse_loss(self.strength(state)[:, 0], strength)


class _Translator(nn.Module):
    """Адаптер LCP: внутреннее состояние ↔ общий формат."""

    def __init__(self, width: int) -> None:
        super().__init__()
        self.to_shared = nn.Linear(width, SHARED_WIDTH)
        self.from_shared = nn.Sequential(
            nn.Linear(SHARED_WIDTH, 2 * width), nn.GELU(), nn.Linear(2 * width, width)
        )


@dataclass(frozen=True, slots=True)
class Body:
    """Устройство восприятия. Разным субъектам даются разные."""

    width: int
    activation: type[nn.Module]
    seed: int


BODIES: Mapping[str, Body] = {
    "GABRIEL": Body(24, nn.Tanh, 1),
    "PROVIDENCE": Body(64, nn.GELU, 2),
    "METATRON": Body(48, nn.SiLU, 3),
    "LUCIFER": Body(40, nn.ReLU, 4),
    "IMPLANT": Body(32, nn.Tanh, 5),  # не субъект: прибор между нервом человека и LCP
}


class LearnedSensorium:
    """Реализация ``Sensorium`` на обученных сетях одного субъекта."""

    def __init__(self, perception: _Perception, translator: _Translator, seed: int) -> None:
        self._perception = perception
        self._translator = translator
        self._rng = np.random.default_rng(seed)

    def inner_state(self, percept: Percept) -> Code:
        """Как это ощущение выглядит внутри самого субъекта."""
        signal = torch.zeros(1, len(CHANNELS))
        signal[0, CHANNELS.index(percept.channel)] = percept.intensity
        with torch.no_grad():
            return np.asarray(self._perception.sense(signal)[0].numpy(), np.float32)

    def encode(self, percept: Percept) -> Code:
        with torch.no_grad():
            shared = self._translator.to_shared(torch.from_numpy(self.inner_state(percept)))
        return np.asarray(shared.numpy(), np.float32)

    def reconstruct(self, code: Code) -> Percept:
        """Воссоздать ощущение в собственном восприятии и узнать его."""
        with torch.no_grad():
            state = self._translator.from_shared(torch.from_numpy(code))
            kind = int(self._perception.name(state).argmax())
            strength = float(self._perception.strength(state)[0])
        return Percept(CHANNELS[kind], min(max(strength, 0.0), 1.0))

    def neutral(self, channel: str) -> Sequence[Percept]:
        """Качества того же рода, что и ``channel``, в случайном порядке и разной силы."""
        family = channel.split(".")[0]
        sensory = family not in ("affect", "attention")
        pool = [
            c
            for c in CHANNELS
            if (c.split(".")[0] not in ("affect", "attention") if sensory else c.startswith(family))
        ]
        picks = self._rng.choice(pool, size=60)
        return [Percept(str(c), float(self._rng.uniform(0.3, 0.9))) for c in picks]


def _learn_to_perceive(perception: _Perception, seed: int) -> None:
    rng = torch.Generator().manual_seed(seed)
    optimiser = torch.optim.Adam(perception.parameters(), lr=5e-3)
    for _ in range(400):
        signal, kind, strength = _stimuli(128, rng)
        loss = perception.loss(perception.sense(signal), kind, strength)
        optimiser.zero_grad()
        loss.backward()  # type: ignore[no-untyped-call]
        optimiser.step()


def _learn_to_translate(
    perceptions: Mapping[str, _Perception], translators: Mapping[str, _Translator]
) -> None:
    """Все испытывают одно и то же и учатся узнавать переданное друг другом."""
    rng = torch.Generator().manual_seed(2053)
    weights = [p for t in translators.values() for p in t.parameters()]
    optimiser = torch.optim.Adam(weights, lr=3e-3)
    for _ in range(500):
        signal, _, _ = _stimuli(128, rng)
        states = {who: p.sense(signal) for who, p in perceptions.items()}
        loss = torch.zeros(())
        for speaker in BODIES:
            code = translators[speaker].to_shared(states[speaker])
            for listener in BODIES:
                heard = translators[listener].from_shared(code)
                loss = loss + nn.functional.mse_loss(heard, states[listener])
        optimiser.zero_grad()
        loss.backward()  # type: ignore[no-untyped-call]
        optimiser.step()


@lru_cache(maxsize=2)
def learned_sensoria(*, translate: bool = True) -> Mapping[str, LearnedSensorium]:
    """Обучить восприятие каждого отдельно, затем адаптеры всех вместе.

    ``translate=False`` оставляет адаптеры необученными: субъекты чувствуют, но
    друг друга не понимают.
    """
    perceptions: dict[str, _Perception] = {}
    translators: dict[str, _Translator] = {}
    for who, body in BODIES.items():
        torch.manual_seed(body.seed)
        perceptions[who] = perception = _Perception(body.width, body.activation)
        translators[who] = _Translator(body.width)
        trained(
            f"perception-{who.lower()}",
            perception,
            partial(_learn_to_perceive, perception, body.seed),
        )
        perception.requires_grad_(False)
    if translate:
        trained(
            "translators",
            nn.ModuleDict(translators),
            partial(_learn_to_translate, perceptions, translators),
        )
    return {
        who: LearnedSensorium(perceptions[who], translators[who], body.seed)
        for who, body in BODIES.items()
    }
