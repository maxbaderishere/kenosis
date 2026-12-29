"""Пункты меню приложения: что запускается и чем оно озвучено. Об окне здесь ничего не известно."""

from __future__ import annotations

import asyncio
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from kenosis.console import converse
from kenosis.learning.sensorium import learned_sensoria
from kenosis.lexicon import look_up
from kenosis.observe.casting import Voices
from kenosis.observe.launch import observe_session
from kenosis.play import play_session
from kenosis.scenarios import SCENARIOS, Scenario
from kenosis.stage import Stage
from kenosis.stories import Council
from kenosis.terminal import Ask

Play = Callable[[Stage, Ask], Awaitable[object]]


@dataclass(frozen=True, slots=True)
class Entry:
    """Пункт меню. ``interactive``: сеанс читает строки из поля ввода.

    ``dialogue``: голоса говорят сами, поэтому беседе нужна отдельная лента.
    """

    title: str
    play: Play
    interactive: bool = True
    dialogue: bool = False


def entries(voices: Callable[[], Voices]) -> dict[str, Entry]:
    """Все пункты. Голоса спрашивают в момент запуска: выбор могли сменить."""
    return {
        "sim-ocean": Entry("Белый океан: Альфа и Бета", _observation(voices, ark=False), dialogue=True),
        "sim-veil": Entry("У Завесы: Альфа, Бета и Ковчег", _observation(voices, ark=True), dialogue=True),
        "sim-shore": Entry("Берег: вы Габриэл", _shore),
        "sim-council": Entry("Пятый сигнал: пять агентов", _council(voices), interactive=False, dialogue=True),
        **{f"run-{name}": Entry(_short(s.title), _scenario(s), interactive=False)
           for name, s in SCENARIOS.items()},
        "lexicon": Entry("Словарь Плеромы", _browse_lexicon),
    }  # fmt: skip


def _observation(voices: Callable[[], Voices], *, ark: bool) -> Play:
    async def play(stage: Stage, ask: Ask) -> None:
        await observe_session(stage, voices(), ark=ark, ask=ask)

    return play


def _council(voices: Callable[[], Voices]) -> Play:
    async def play(stage: Stage, _: Ask) -> None:
        mode = voices()
        if mode not in (Voices.LOCAL, Voices.MIX):
            raise ValueError(f"Для пяти агентов выберите «{Voices.LOCAL}» или «{Voices.MIX}».")
        await play_session(Council(), stage, 1, mode is Voices.MIX, [], mix=True)

    return play


def _scenario(scenario: Scenario) -> Play:
    async def play(stage: Stage, _: Ask) -> None:
        # У сценария свой цикл с виртуальным временем, поэтому ему нужен отдельный поток.
        await asyncio.to_thread(scenario.run, stage)

    return play


async def _shore(stage: Stage, ask: Ask) -> None:
    stage.note("Готовлю органы чувств. Первый запуск обучает сети и длится около 20 секунд.")
    await asyncio.to_thread(learned_sensoria)
    await converse(ask, stage)


async def _browse_lexicon(stage: Stage, ask: Ask) -> None:
    """Искать термины, пока пользователь не закончит."""
    stage.scene("Словарь Плеромы")
    stage.note("Введите часть имени, например tehom. Пустая строка покажет весь словарь.")
    while (words := await ask()) is not None:
        for term in (found := look_up(words.strip())):
            stage.note(str(term))
        if not found:
            stage.note(f"В словаре нет имени «{words.strip()}».")


def _short(title: str) -> str:
    """Название без ссылки на источник в скобках."""
    return re.sub(r"\s*\([^()]*\)$", "", title)
