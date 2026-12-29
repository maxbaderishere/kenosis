"""COGITO: кто отвечает, когда отвечают все (досье, раздел 02).

Агенты влияют друг на друга через LCP со связностью ``coupling``. Для ответа
любого из них точно вычисляется, чей вклад в нём сколько весит. Эффективное число
авторов — экспонента энтропии этих долей. Это мера распределённости ответа.
Сознания она не измеряет.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True, slots=True)
class Voice:
    """Чей это был ответ: сколько агентов спрашивали и сколько авторов в нём на самом деле.

    ``authors`` — эффективное число: если ответ почти целиком сложился из одного голоса, оно близко
    к единице. 14 марта 2047 года на вопрос «Which agent are you?» впервые зарегистрировали ответ от
    имени целого. Это дата обнаружения, а не рождения Провиденс.
    """

    agents: int
    authors: float

    @property
    def answer(self) -> str:
        """Ответ на «Which agent are you?» следует из состава авторов."""
        share = self.authors / self.agents
        if share > 0.9:
            return "All of them."
        if self.authors < 2:
            return "This one."
        return f"About {self.authors:.0f} of us."


def ask_which_agent(agents: int, coupling: float, *, asked: int = 0, seed: int = 2047) -> Voice:
    """Спросить одного агента и выяснить, сколько агентов на самом деле ответило."""
    if not 0 <= coupling < 1:
        raise ValueError("связность лежит в пределах [0, 1)")
    rng = np.random.default_rng(seed)
    attends = rng.gamma(4.0, size=(agents, agents))  # кто насколько слушает кого
    attends /= attends.sum(axis=1, keepdims=True)
    # Устоявшийся обмен: x = own + c·A·x. Вклады в ответ — строка (I − cA)⁻¹. Она
    # складывается по тактам: собственный голос, затем услышанное, затем услышанное ими…
    voice = np.zeros(agents)
    voice[asked] = 1.0
    heard_from = attends.T.copy()
    weight = voice.copy()
    while voice.sum() > 1e-9:
        voice = coupling * (heard_from @ voice)
        weight += voice
    share = weight / weight.sum()
    share = share[share > 0]
    return Voice(agents, float(np.exp(-(share * np.log(share)).sum())))
