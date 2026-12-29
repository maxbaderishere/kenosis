"""Запуск наблюдения: голоса, органы чувств, сеанс и тот, кто его ведёт."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import replace

from kenosis.learning.sensorium import learned_sensorium
from kenosis.llm import ChatModel, Model
from kenosis.observe.casting import PACES, Casting, Voices, voiced_by
from kenosis.observe.director import Director
from kenosis.observe.names import NAMES, distinct
from kenosis.observe.session import Observation
from kenosis.providers import assigned
from kenosis.qualia.adapter import Sensorium
from kenosis.qualia.terms import QLevel
from kenosis.stage import Stage
from kenosis.terminal import Ask, keyboard


async def observe_session(stage: Stage, voices: Voices = Voices.LOCAL, *, ark: bool = False,
                          rounds: int | None = None, ask: Ask = keyboard,
                          names: Sequence[str] = NAMES, brains: Sequence[str] = (),
                          ceiling: QLevel = QLevel.SENSORY) -> bool:
    """Провести сеанс. С ``rounds`` ведущего нет, беседа заканчивается сама."""
    pace = PACES[voices]
    if rounds is not None:
        if pace.endless:
            raise ValueError("Бесконечный диалог не делится на раунды, уберите --rounds")
        if not 1 <= rounds <= 10:
            raise ValueError("Число раундов должно быть от 1 до 10")
        pace = replace(pace, limit=rounds)
    cast = distinct(names)
    casting, slots = Casting(voices, ark=ark), assigned(brains, cast)
    models = [casting.voice(name, slots.get(name, "")) for name in cast]
    if voices is Voices.LOCAL:
        stage.note("Локальная демонстрация по правилам, без LLM.")
    else:
        for name, model in zip(cast, models, strict=True):
            stage.note(f"{name}: {voiced_by(model)}.")
        stage.note(_budget(models, pace.limit))
    stage.note("Готовлю органы чувств и LCP. Для новых имён это занимает несколько секунд.")
    sensoria = {name: await asyncio.to_thread(learned_sensorium, name) for name in cast}

    async def recruit(name: str, slot: str) -> tuple[Model, Sensorium]:
        model = casting.voice(name, slot.upper())
        if voices is not Voices.LOCAL:
            limit = "Без предела запросов" if pace.limit is None else f"До {pace.limit} запросов"
            stage.note(f"{name}: {voiced_by(model)}. {limit}.")
        return model, await asyncio.to_thread(learned_sensorium, name)

    stage.scene("У Завесы" if ark else "Белый океан")
    session = Observation(stage, models, names=cast, sensoria=sensoria, recruit=recruit, ark=ark,
                          pace=pace, ceiling=ceiling)
    if rounds is not None:
        return await session.run_rounds()
    await Director(session).run(ask)
    return True


def _budget(models: Sequence[Model], limit: int | None) -> str:
    if limit is None:
        return ("API включён. Предела запросов нет: кредиты расходуются, пока сеанс открыт."
                " Счётчик покажет /статус, завершит /выход.")
    online = sum(isinstance(model, ChatModel) for model in models)
    return f"API включён. До {limit} запросов на голос, всего до {online * limit}."
