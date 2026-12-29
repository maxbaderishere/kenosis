"""Запуск наблюдения: голоса, органы чувств, сеанс и тот, кто его ведёт."""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from dataclasses import replace

from kenosis.learning.sensorium import learned_sensorium
from kenosis.language import Language
from kenosis.llm import ChatModel, Model
from kenosis.observe.casting import PACES, Casting, Voices, voiced_by
from kenosis.observe.director import Director
from kenosis.observe.names import NAMES, distinct
from kenosis.observe.plan import Part, Plan
from kenosis.observe.session import Observation
from kenosis.providers import assigned
from kenosis.qualia.adapter import Sensorium
from kenosis.qualia.terms import QLevel
from kenosis.stage import Stage
from kenosis.terminal import Ask, keyboard

MOST_ROUNDS = 10


async def observe_session(stage: Stage, voices: Voices = Voices.LOCAL, *, ark: bool = False,
                          rounds: int | None = None, ask: Ask = keyboard,
                          names: Sequence[str] = NAMES, brains: Sequence[str] = (),
                          ceiling: QLevel = QLevel.SENSORY) -> bool:
    """Провести сеанс без особых условий: только состав, глубина и Завеса."""
    plan = Plan(parts=tuple(Part(name) for name in distinct(names)), ceiling=int(ceiling), ark=ark,
                title="У Завесы" if ark else "Белый океан")
    return await simulate(stage, plan, voices, rounds=rounds, ask=ask, brains=brains)


async def simulate(stage: Stage, plan: Plan, voices: Voices = Voices.LOCAL, *,
                   rounds: int | None = None, ask: Ask = keyboard, brains: Sequence[str] = (),
                   model: str = "", language: Language = Language.RUSSIAN) -> bool:
    """Провести сеанс по сценарию. С ``rounds`` ведущего нет, беседа заканчивается сама.

    Пределы берегут платные запросы, поэтому к Ollama они не относятся.
    """
    pace, ark, free = PACES[voices], plan.ark, voices is Voices.OLLAMA
    if plan.limit is not None and not free:
        pace = replace(pace, limit=plan.limit)
    if rounds is not None:
        if voices is Voices.ENDLESS:
            raise ValueError("Бесконечный диалог не делится на раунды, уберите --rounds")
        if rounds < 1 or rounds > MOST_ROUNDS and not free:
            raise ValueError(f"Число раундов должно быть от 1 до {MOST_ROUNDS}, больше можно только с Ollama")
        if plan.cues:
            raise ValueError("События по времени приходят только в сеансе с ведущим, уберите --rounds")
        pace = replace(pace, limit=rounds, endless=False)
    cast = plan.names
    casting, slots = Casting(voices, ark=ark, model=model, language=language), assigned(brains, cast)
    models = [casting.voice(name, slots.get(name, "")) for name in cast]
    if voices is Voices.LOCAL:
        stage.note("Локальная демонстрация по правилам, без LLM.")
    else:
        for name, voice in zip(cast, models, strict=True):
            stage.note(f"{name}: {voiced_by(voice)}.")
        stage.note("Модели работают через Ollama. Запросы бесплатны и без предела, события не уходят в сеть."
                   if free else _budget(models, pace.limit))
    if ark and plan.ceiling < QLevel.EMPATHIC:
        stage.note(f"Вскрыть Ковчег можно только на {QLevel.EMPATHIC}, а потолок сейчас Q-{plan.ceiling}."
                   " Поднять его: /уровень Q-4.")
    stage.note("Готовлю органы чувств и LCP. Для новых имён это занимает несколько секунд.")
    sensoria = {name: await asyncio.to_thread(learned_sensorium, name) for name in cast}

    async def recruit(name: str, slot: str) -> tuple[Model, Sensorium]:
        newcomer = casting.voice(name, slot.upper())
        if voices is not Voices.LOCAL:
            limit = "Без предела запросов" if pace.limit is None else f"До {pace.limit} запросов"
            stage.note(f"{name}: {voiced_by(newcomer)}. {limit}.")
        return newcomer, await asyncio.to_thread(learned_sensorium, name)

    stage.scene(plan.title)
    session = Observation(stage, models, names=cast, sensoria=sensoria, recruit=recruit, ark=ark,
                          pace=pace, ceiling=QLevel(plan.ceiling), setting=plan.setting)
    if rounds is not None:
        return await session.run_rounds()
    await Director(session, plan.cues).run(ask)
    return True


def _budget(models: Sequence[Model], limit: int | None) -> str:
    if limit is None:
        return ("API включён. Предела запросов нет: кредиты расходуются, пока сеанс открыт."
                " Счётчик покажет /статус, завершит /выход.")
    online = sum(isinstance(model, ChatModel) for model in models)
    return f"API включён. До {limit} запросов на голос, всего до {online * limit}."
