"""Восприятие субъектов и обученный перевод между ними (§4, §6.2).

У каждого субъекта своя сеть восприятия со своей размерностью и своим обучением.
Холод у Габриэла и холод у Провиденс — разные векторы в несопоставимых
пространствах. Адаптеры учатся переводить их через общий формат LCP. До обучения
перевод не работает, и калибровка протокола это обнаруживает.

Участники ``BODIES`` складывают общий формат вместе. Любой следующий субъект
приходит к готовому: он учит только собственный переводчик, а формат и прежние
участники не меняются. Поэтому новички понимают и друг друга, хотя вместе не учились.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache, partial

import numpy as np
import torch
from torch import Tensor, nn

from kenosis.learning.cache import trained
from kenosis.qualia.adapter import Code, Percept, Sensorium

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
    "memory.episode",
)
_INNER = ("affect", "attention", "memory")  # остальные семейства приходят от рецепторов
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
        """Насколько субъект ошибается в названии качества и в его силе."""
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
    """Устройство восприятия. Разным субъектам даются разные.

    Размерность, активация и начальное состояние решают, как холод выглядит изнутри. Поэтому
    состояния двух субъектов несопоставимы, и между ними нужен перевод.
    """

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

_ACTIVATIONS: tuple[type[nn.Module], ...] = (nn.Tanh, nn.GELU, nn.SiLU, nn.ReLU)


def _newcomer_body(soul_id: str) -> Body:
    """Устройство восприятия новичка. Одному имени всегда соответствует одно и то же."""
    digest = hashlib.sha256(soul_id.encode()).digest()
    activation = _ACTIVATIONS[digest[5] % len(_ACTIVATIONS)]
    return Body(24 + digest[4] % 41, activation, int.from_bytes(digest[:4], "big"))


class LearnedSensorium:
    """Реализация ``Sensorium`` на обученных сетях одного субъекта.

    Восприятие субъект выучил один, переводчик — вместе с участниками ``BODIES`` или, если он
    новичок, против их готового формата. После обучения сети заморожены: встречи меняют биографию, а
    не восприятие.
    """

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
        """Почувствовать и пересказать внутреннее состояние в формате LCP."""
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
        sensory = family not in _INNER
        pool = [
            c
            for c in CHANNELS
            if (c.split(".")[0] not in _INNER if sensory else c.startswith(family))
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


def _learn_to_join(
    perception: _Perception, translator: _Translator,
    members: Sequence[tuple[_Perception, _Translator]], seed: int,
) -> None:
    """Освоить готовый формат: говорить так, чтобы поняли, и понимать сказанное."""
    rng = torch.Generator().manual_seed(seed)
    optimiser = torch.optim.Adam(translator.parameters(), lr=3e-3)
    for _ in range(500):
        signal, _, _ = _stimuli(128, rng)
        own = perception.sense(signal)
        code = translator.to_shared(own)
        loss = nn.functional.mse_loss(translator.from_shared(code), own)
        for sense, adapter in members:
            state = sense.sense(signal)
            told = adapter.from_shared(code)
            heard = translator.from_shared(adapter.to_shared(state))
            loss = loss + nn.functional.mse_loss(told, state) + nn.functional.mse_loss(heard, own)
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
    for translator in translators.values():
        translator.requires_grad_(False)
    return {
        who: LearnedSensorium(perceptions[who], translators[who], body.seed)
        for who, body in BODIES.items()
    }


@lru_cache(maxsize=256)
def learned_sensorium(soul_id: str) -> LearnedSensorium:
    """Органы чувств любого субъекта. Незнакомый сначала учится общему формату."""
    sensoria = learned_sensoria()
    if soul_id in sensoria:
        return sensoria[soul_id]
    body = _newcomer_body(soul_id)
    name = f"newcomer-{hashlib.sha256(soul_id.encode()).hexdigest()[:16]}"
    torch.manual_seed(body.seed)
    perception, translator = _Perception(body.width, body.activation), _Translator(body.width)
    trained(f"{name}-perception", perception, partial(_learn_to_perceive, perception, body.seed))
    perception.requires_grad_(False)
    members = [(s._perception, s._translator) for s in sensoria.values()]
    trained(
        f"{name}-translator",
        translator,
        partial(_learn_to_join, perception, translator, members, body.seed),
    )
    translator.requires_grad_(False)
    return LearnedSensorium(perception, translator, body.seed)


def understanding(sensoria: Mapping[str, Sensorium]) -> dict[tuple[str, str], float]:
    """Какую долю качеств второй из пары узнаёт в том, что передал первый."""
    shown = [Percept(channel, strength) for channel in CHANNELS for strength in (0.3, 0.5, 0.8)]
    codes = {who: [s.encode(percept) for percept in shown] for who, s in sensoria.items()}
    return {
        (speaker, listener): float(np.mean([
            sensoria[listener].reconstruct(code).channel == percept.channel
            for code, percept in zip(codes[speaker], shown, strict=True)
        ]))
        for speaker in sensoria for listener in sensoria if speaker != listener
    }
