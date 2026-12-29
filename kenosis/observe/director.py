"""Пульт ведущего: строки с клавиатуры становятся событиями среды и командами."""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass

from kenosis.errors import NullSpaceError, SpaceError
from kenosis.matter import PREFIX
from kenosis.observe.depth import parse_level
from kenosis.observe.feed import shown
from kenosis.observe.names import OUTSIDER
from kenosis.observe.ocean import CALM, ICE, WATER
from kenosis.observe.orders import CHANGE, CREATE, DISSOLVE, named
from kenosis.observe.plan import MAX_TEXT, Cue
from kenosis.observe.session import OVER, Observation
from kenosis.qualia.terms import QLevel
from kenosis.space import Access, SceneObject
from kenosis.terminal import Ask

EXIT, EVENT = "/выход", "/событие"


@dataclass(frozen=True, slots=True)
class Command:
    """Команда ведущего. Её вводят с клавиатуры: реплика голоса командой не становится."""

    about: str
    run: Callable[[str], Awaitable[None]]
    needs_ocean: bool = False  # в закрытом океане не действует


class Director:
    """Пульт ведущего: ведёт сеанс по его строкам и по событиям, назначенным заранее.

    Строка без знака / — обращение извне, его слышат все. Строка со знаком / — команда: сменить
    обстановку, изолировать, разрушить или открыть океан, изменить глубину связи.

    Голоса сюда доступа не имеют. Реплика, похожая на команду ведущего, останется репликой. О
    моделях пульт ничего не знает.
    """

    def __init__(self, session: Observation, cues: Iterable[Cue] = ()) -> None:
        self._session = session
        self._cues = deque(sorted(cues, key=lambda cue: cue.after))
        self._stage = session.stage
        self.commands = {
            EVENT: Command("что-то случилось в самой среде, например /событие Пошёл снег", self._event, True),
            CREATE: Command("добавить предмет — /создать имя: вид", self._add, True),
            CHANGE: Command("изменить предмет — /изменить имя: новый вид", self._edit, True),
            DISSOLVE: Command("удалить любой предмет — /убрать имя", self._remove, True),
            "/окружение": Command("сменить обстановку — /окружение описание", self._environment, True),
            "/сброс": Command("вернуть исходное окружение, сохранив предметы", self._reset, True),
            "/статус": Command("доступ и целостность океана, расход запросов", self._status),
            "/попытка": Command("принудительное воздействие, Завеса выдержит", self._force, True),
            "/раскрытие": Command("LΩ попадает в среду, океан разрушится", self._reveal, True),
            "/раскол": Command("две версии воды под одним номером", self._split, True),
            "/телеметрия": Command("потерять или вернуть телеметрию", self._telemetry, True),
            "/сверить": Command("сверить сцену и снять изоляцию", self._reconcile, True),
            "/уровень": Command("глубина связи и её потолок, например /уровень Q-4", self._limit, True),
            "/принудить": Command("поднять глубину без согласия, вплоть до /принудить Q-5",
                                  self._impose, True),
            "/закрыть": Command("закрыть океан штатно", self._close, True),
            "/новый": Command("открыть следующий океан и впустить всех", self._renew),
            "/журнал": Command("выгрузка журнала: карточка, лента событий, сводка узла", self._show_journal),
            "/беседа": Command("всё, что говорили в этом океане", self._show_talk),
            "/ведущий": Command("внешний журнал по всем океанам", self._show_records),
            "/помощь": Command("этот список", self._help),
        }
        if session.can_admit:
            self.commands["/впустить"] = Command("новый участник, например /впустить Гамма",
                                                 self._admit, True)

    async def run(self, ask: Ask) -> None:
        """Вести беседу, пока ведущий не выйдет или ввод не закончится."""
        await self._session.begin()
        clock = asyncio.get_running_loop().time
        began = clock()
        typing: asyncio.Future[str | None] | None = None
        try:
            self._stage.offer(self._hints())
            if not self._stage.guided:
                await self._help("")
            while True:
                typing = typing or asyncio.ensure_future(ask())
                due = max(0.0, began + self._cues[0].after - clock()) if self._cues else None
                await asyncio.wait({typing}, timeout=due)
                if typing.done():
                    raw, typing = typing.result(), None
                    if raw is None:
                        return
                else:
                    cue = self._cues.popleft()
                    self._stage.note(f"По сценарию, {cue.after} с: {cue.line}")
                    # Обычный текст в сценарии — событие среды, а не слова ведущего.
                    raw = cue.line if cue.line.lstrip().startswith("/") else f"{EVENT} {cue.line}"
                line = "".join(c for c in raw if c.isprintable()).strip()
                if line.lower() == EXIT:
                    return
                if line:
                    await self.handle(line)
        finally:
            if typing is not None:
                typing.cancel()
            await self._session.finish()

    async def handle(self, line: str) -> None:
        """Исполнить одну строку ведущего: обращение или команду."""
        if not line.startswith("/"):
            self._address(line)
            return
        word, _, rest = line.partition(" ")
        command, space = self.commands.get(word.lower()), self._session.space
        if command is None:
            self._stage.refuse(f"Команды {word} нет.")
            if not self._stage.guided:
                await self._help("")
        elif command.needs_ocean and space.access is Access.CLOSED:
            self._stage.refuse(f"{OVER}." if self._session.over
                               else f"{space.ref} уже закрыт. Следующий океан откроет /новый.")
        else:
            try:
                await command.run(rest.strip())
            except NullSpaceError as error:
                self._stage.refuse(f"Команда отклонена: {str(error).replace(PREFIX, '')}.")

    def _hints(self) -> tuple[str, ...]:
        levels = (f"{command} Q-{n}" for command, top in (("/уровень", 4), ("/принудить", 5))
                  for n in range(1, top + 1))
        return (*self.commands, f"/сверить {CALM}", f"/сверить {ICE}", *levels, EXIT)

    def _address(self, text: str) -> None:
        try:
            self._session.space.address(text)
        except SpaceError as refusal:
            self._stage.refuse(f"Участники вас не услышали. {refusal}.")

    # --- команды ---

    async def _event(self, text: str) -> None:
        self._session.space.inject(text)

    async def _add(self, request: str) -> None:
        self._session.ocean.matter.add(*named(request))

    async def _edit(self, request: str) -> None:
        self._session.ocean.matter.edit(*named(request))

    async def _remove(self, request: str) -> None:
        self._session.ocean.matter.remove(request)

    async def _environment(self, request: str) -> None:
        if not request or len(request) > MAX_TEXT:
            self._stage.refuse(f"Опишите окружение после /окружение (от 1 до {MAX_TEXT} знаков).")
            return
        self._session.ocean.set_environment(request)

    async def _reset(self, _: str) -> None:
        self._session.ocean.reset_environment()

    async def _help(self, _: str) -> None:
        self._stage.note(f"Обычный текст участники услышат как «{OUTSIDER}». Команды:")
        self._stage.rows([
            *((name, command.about) for name, command in self.commands.items()),
            (EXIT, "завершить сеанс"),
        ])

    async def _status(self, _: str) -> None:
        self._session.show_state()
        spent = ", ".join(f"{v.who} {v.calls}" for v in self._session.voices.values())
        self._stage.note(f"Запросов: {spent}.")
        for line in ("", *self._session.ocean.log.card_lines(), ""):
            self._stage.line(line)
        self._stage.line(self._session.world.supervisor.card(self._session.space.ref))

    async def _force(self, _: str) -> None:
        if self._session.over:
            self._stage.refuse(f"{OVER}.")
            return
        await self._session.force_attempt()
        self._stage.note("Завеса выдержала. Беседа завершена, океан цел. Новую начнёт /новый.")
        self._session.show_state()

    async def _reveal(self, _: str) -> None:
        self._session.world.supervisor.aletheia(self._session.space.ref)

    async def _split(self, _: str) -> None:
        space = self._session.space
        water = next(o for o in space.objects if o.object_id == WATER)
        other = ICE if water.state != ICE else CALM
        self._session.world.supervisor.attest(space.ref, SceneObject(WATER, water.version, other))
        self._stage.note(
            f"Подтверждены две воды версии {water.version}: «{water.state}» и «{other}»."
            f" Согласовать: /сверить {water.state} или /сверить {other}."
        )
        self._session.show_state()

    async def _telemetry(self, _: str) -> None:
        watch, ref = self._session.world.supervisor, self._session.space.ref
        if watch.dark(ref):
            watch.telemetry_restored(ref)
            self._stage.note("Телеметрия вернулась. Изоляцию снимет /сверить.")
        else:
            watch.telemetry_lost(ref)
            self._stage.note("Телеметрия пропала. Цел ли океан, снаружи больше не видно.")
        self._session.show_state()

    async def _reconcile(self, agreed: str) -> None:
        watch, space = self._session.world.supervisor, self._session.space
        if space.access is Access.OPEN:
            self._stage.refuse("Сверять нечего: океан открыт.")
        elif watch.dark(space.ref):
            self._stage.refuse("Без телеметрии проверить сцену нечем. Сначала верните её: /телеметрия.")
        elif space.conflicts and not agreed:
            self._stage.refuse("Назовите согласованное состояние воды, например: /сверить гладь.")
        else:
            await watch.restore(space.ref, dict.fromkeys(space.conflicts, agreed))
            self._session.show_state()

    async def _limit(self, raw: str) -> None:
        try:
            if raw:
                await self._session.bond.limit(parse_level(raw))
        except NullSpaceError as refusal:
            self._stage.refuse(f"Потолок не изменён: {refusal}.")
        self._stage.note(self._session.bond.describe())

    async def _impose(self, raw: str) -> None:
        try:
            await self._session.bond.impose(parse_level(raw))
        except NullSpaceError as refusal:
            self._stage.refuse(f"Глубина не изменена: {refusal}.")

    async def _close(self, _: str) -> None:
        if self._session.over:  # иначе штатное закрытие отменило бы раскрытие
            self._stage.refuse(f"{OVER}.")
            return
        self._session.world.directory.close(self._session.space.ref)

    async def _renew(self, _: str) -> None:
        try:
            await self._session.renew()
        except ValueError as error:
            self._stage.refuse(f"{error}. Прожитое покажут /беседа, /журнал и /ведущий, сеанс завершит {EXIT}.")

    async def _admit(self, request: str) -> None:
        name, _, slot = request.partition("=")
        try:
            await self._session.admit(name, slot.strip())
        except ValueError as error:
            self._stage.refuse(f"{error}.")

    async def _show_journal(self, _: str) -> None:
        self._stage.line("\n" + self._session.ocean.log.render())

    async def _show_talk(self, _: str) -> None:
        self._stage.note("Беседа целиком:")
        for event in self._session.space.events:
            if line := shown(event):
                self._stage.speech(*line)

    async def _show_records(self, _: str) -> None:
        watch = self._session.world.supervisor
        refs = (ocean.space.ref for ocean in self._session.oceans)
        reports = [watch.render(ref) for ref in refs if watch.records(ref)]
        if reports:
            self._stage.line("\n" + "\n\n".join(reports))
        else:
            self._stage.note("Событий ведущего пока не было.")
