"""Пошаговая игра. Модель выбирает действие, мир связывает его с участником."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Callable, Mapping

from kenosis.errors import NullSpaceError
from kenosis.llm import CallError
from kenosis.matter import Matter, is_deed, thing_name
from kenosis.personality import Meeting, Recollection
from kenosis.providers import MIX_SLOTS, PROVIDERS, assigned, configuration, remote
from kenosis.reflection import reflect
from kenosis.roles import Action, Brain, Character, Story, Tool
from kenosis.space import Access, SceneEvent
from kenosis.stage import Stage
from kenosis.world import World

MAX_CALLS = 5


class Script:
    """Локальный участник для воспроизводимого прогона без API."""

    def __init__(self, actions: tuple[Action, ...]) -> None:
        self.actions = iter(actions)

    async def choose(self, persona: str, history: tuple[str, ...],
                     tools: list[dict[str, object]]) -> Action:
        """Взять следующее действие сценария. Когда они кончились, молчать."""
        return next(self.actions, ("silence", {}))


class Player:
    """Участник игры: персонаж, тот, кто за него выбирает, и личная память.

    ``history`` хранит последние события и вытесняет старые, ``notes`` живут до конца игры.
    Остальные участники их не видят. ``seen`` хранит всё, что он видел в сцене: из этого после встречи
    он выберет, что запомнить.
    """

    def __init__(self, character: Character, brain: Brain) -> None:
        self.character = character
        self.brain = brain
        self.history: deque[str] = deque(maxlen=24)
        self.notes: list[str] = []
        self.seen: list[tuple[int, str]] = []

    def remember(self, text: str) -> str:
        """Сохранить заметку для себя."""
        self.notes.append(text)
        return "Записано."

    def recall(self, query: str) -> str:
        """Найти среди своих заметок до пяти последних подходящих."""
        matches = [note for note in self.notes if query.casefold() in note.casefold()]
        return " | ".join(matches[-5:]) or "Совпадений нет."


class Game:
    """Пошаговая игра по одному сюжету в собственном мире.

    Здесь участники ходят по очереди: так удобнее тратить запросы к моделям. В остальной симуляции
    очереди нет, см. ``kenosis.observe``. Договоров QUALIA в игре не заключают, общение идёт словами
    и предметами.

    Уйти можно в любой момент без чужого согласия, но вернуться до конца игры уже нельзя.
    """

    def __init__(self, story: Story, characters: Mapping[str, type[Character]],
                 brains: Mapping[str, Brain], stage: Stage, *, max_calls: int = MAX_CALLS) -> None:
        self.stage = stage
        self.max_calls = max_calls
        self.story = story
        self.world = World()
        self.space = self.world.directory.open("PLAY")
        self.players: dict[str, Player] = {}
        for who in story.cast:
            if who in self.players or who not in characters or characters[who].name != who:
                raise ValueError(f"Проверьте состав персонажей, роль {who}")
            subject = self.world.subject(who, policy=lambda _: False).subject
            self.players[who] = Player(characters[who](subject), brains[who])
        self.matter = Matter(self.space, self.world.links)
        self.gone: set[str] = set()  # ушли сами и до конца игры не вернутся
        self.space.on_event.subscribe(self._receive)

    def _receive(self, event: SceneEvent) -> None:
        for who in event.audience:
            line = f"{event.actor or 'Среда'}: {event.description}"
            self.players[who].history.append(line)
            self.players[who].seen.append((event.index, line))
        if event.actor and event.event_id.startswith("SAY-"):
            self.stage.speech(event.actor, event.description)
        elif is_deed(event):
            self.stage.note(f"{event.actor} {event.description}")

    def _tools(self, who: str) -> dict[str, Tool]:
        player = self.players[who]

        def speak(text: str) -> str:
            self.space.say(who, text)
            return ""

        def deed(act: Callable[..., object]) -> Callable[..., str]:
            def perform(**args: str) -> str:
                act(who, **args)
                return "Готово, это увидели все."

            return perform

        def leave(farewell: str) -> str:
            self.space.say(who, farewell)
            self.gone.add(who)
            return ""

        available = (
            Tool("speak", "Произнести реплику и закончить ход.", {"text": "Реплика"}, speak),
            Tool("silence", "Молча закончить ход.", {}, lambda: ""),
            Tool("remember", "Сохранить личную заметку до конца игры.",
                 {"text": "Заметка"}, player.remember),
            Tool("recall", "Найти до пяти последних личных заметок по подстроке.",
                 {"query": "Фрагмент текста"}, player.recall),
            Tool("leave", "Попрощаться и навсегда покинуть Нулевое пространство. Ничьё согласие не нужно.",
                 {"farewell": "Последняя реплика"}, leave),
            Tool("create_object", "Материализовать в сцене свой предмет. Его увидят все.",
                 {"name": "Имя предмета", "look": "Как он выглядит"}, deed(self.matter.create)),
            Tool("change_object", "Изменить вид предмета, который есть в сцене.",
                 {"name": "Имя предмета", "look": "Новый вид"}, deed(self.matter.change)),
            Tool("dissolve_object", "Убрать из сцены предмет, созданный тобой.",
                 {"name": "Имя предмета"}, deed(self.matter.dissolve)),
            *player.character.tools(), *self.story.tools(who),
        )
        tools = {tool.name: tool for tool in available}
        if len(tools) != len(available):
            raise ValueError(f"Совпали имена действий у {who}")
        return tools

    async def turn(self, who: str) -> None:
        """Один ход: действия до реплики, молчания или ухода, но не больше ``max_calls``.

        Кривой вызов модель может повторить. Второй подряд считается молчанием.
        """
        player = self.players[who]
        role = (f"Ты {who}. {player.character.persona}\nУчастники: {', '.join(self.story.cast)}."
                f"\n{self.story.premise}")
        malformed = False
        for remaining in range(self.max_calls, 0, -1):
            tools = self._tools(who)
            things = "; ".join(f"«{thing_name(o.object_id)}»: {o.state}" for o in self.matter.look_around(who))
            try:
                name, args = await player.brain.choose(
                    f"{role}\nПредметы в сцене: {things or 'нет'}.\nОсталось вызовов в этом ходу: {remaining}.",
                    (*player.character.personality.lines(), *player.history), [t.schema() for t in tools.values()],
                )
            except CallError:
                name, args = "", {}
            if name not in tools:
                if malformed:
                    self.stage.log("WARN", f"{who}: второй неверный вызов подряд, ход окончен молчанием.")
                    return
                malformed = True
                player.history.append("Ошибка: нужен ровно один вызов доступного инструмента.")
                continue
            malformed = False
            try:
                result = tools[name].call(args)
            except (ValueError, NullSpaceError) as exc:
                player.history.append(f"Ошибка {name}: {exc}")
                continue
            if name == "leave":
                await self.world.coordinator.leave(self.space.ref, who)
                self.stage.note(f"{who} покидает пространство по собственному решению.")
            if name in ("speak", "silence", "leave"):
                return
            player.history.append(f"Личное действие {name} {args}: {result}")
        self.stage.log("WARN", f"{who} исчерпал запросы на ход.")

    async def run(self, rounds: int) -> str | None:
        """Сыграть до развязки или до конца раундов. ``None``: развязка осталась открытой."""
        if not 1 <= rounds <= 10:
            raise ValueError("Число раундов должно быть от 1 до 10")
        self.stage.scene(self.story.title)
        self.stage.note(self.story.premise)
        self.world.enter(self.space, *self.story.cast)
        try:
            for _ in range(rounds):
                for who in self.story.cast:
                    if who in self.gone:
                        continue
                    await self.turn(who)
                    outcome = self.story.outcome()
                    if outcome is not None:
                        self.space.inject(outcome)
                        self.stage.note(outcome)
                        return outcome
                if not self.space.members:
                    self.stage.note("Все участники ушли сами. Развязка остаётся открытой.")
                    return None
            self.stage.note("Раунды закончились. Развязка остаётся открытой.")
            return None
        finally:
            for who in self.story.cast:
                await self.world.coordinator.leave(self.space.ref, who)
            self.world.directory.close(self.space.ref)

    async def reflect(self, meeting: str) -> None:
        """После встречи каждый выбирает, что из неё запомнить. Все думают одновременно.

        ``meeting`` — имя встречи, для одной личности оно не повторяется. Итог и всё забытое видит
        только ведущий. Сбой одной модели не мешает остальным и сообщается после них.
        """
        if self.space.access is not Access.CLOSED:
            raise RuntimeError("Встреча ещё не закончилась")

        async def settle(who: str, player: Player) -> None:
            events = tuple(Recollection(f"{meeting}/{index}", line) for index, line in player.seen)
            change = await reflect(player.brain, player.character.personality, Meeting(meeting, events))
            for line in change.lines() if change else ("выбор не принят, личность прежняя",):
                self.world.supervisor.remark(self.space.ref, f"{who} / {line}")

        results = await asyncio.gather(
            *(settle(who, player) for who, player in self.players.items()), return_exceptions=True)
        for result in results:
            if isinstance(result, BaseException):
                raise result


async def play_session(story: Story, stage: Stage, rounds: int, live: bool,
                       assignments: list[str], *, mix: bool = False) -> str | None:
    """Собрать состав и модели для сюжета и сыграть его."""
    from kenosis.characters import CHARACTERS

    brains: dict[str, Brain] = {}
    max_calls = 3 if mix else MAX_CALLS
    if live:
        slots = assigned(assignments, story.cast)
        if unknown := set(slots.values()) - PROVIDERS.keys():
            raise ValueError(f"Модели {', '.join(sorted(unknown))} нет. Доступны {', '.join(PROVIDERS)}")
        config = configuration()
        defaults = MIX_SLOTS if mix else ("A",)
        for index, who in enumerate(story.cast):
            model = remote(slots.get(who, defaults[index % len(defaults)]), config)
            brains[who] = model
            stage.note(f"{who} — {model.model}")
        stage.note(f"API включён. До {rounds * max_calls} запросов на персонажа, "
                   f"всего до {rounds * max_calls * len(story.cast)}.")
    else:
        if assignments:
            raise ValueError("Для --brain нужен --live")
        stage.note("Локальная демонстрация по сценарию без LLM.")
        brains = {who: Script(story.demo(who)) for who in story.cast}
    return await Game(story, CHARACTERS, brains, stage, max_calls=max_calls).run(rounds)
