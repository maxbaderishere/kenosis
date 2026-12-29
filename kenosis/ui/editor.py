"""Сценарии ведущего: список сохранённых, конструктор и запуск."""

from __future__ import annotations

import asyncio
from pathlib import Path

from textual import on
from textual.app import ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.widgets import Button, Checkbox, Input, Label, OptionList, Select, Static, TextArea
from textual.widgets.option_list import Option

from kenosis.language import Language
from kenosis.llm import ModelError
from kenosis.observe.casting import Voices
from kenosis.observe.depth import MEANING
from kenosis.observe.plan import Cue, Part, Plan, PlanError, PlanStore, Thing
from kenosis.ollama import OLLAMA_MODELS, installed
from kenosis.qualia.terms import QLevel
from kenosis.ui.dialogs import PlaceMenu, ThingDialog
from kenosis.ui.rows import Column, Rows

_LEVELS = [(f"{level}, {MEANING[level]}", int(level)) for level in QLevel if level is not QLevel.UNITY]


class PlanEditor(Horizontal):
    """Поля хранят черновик. Сценарием он становится только после проверки в ``Plan``."""

    class Launch(Message):
        """Проверенный сценарий, который пора запустить, и выбранные для него голоса."""

        def __init__(self, plan: Plan, voices: Voices, model: str = "",
                     language: Language = Language.RUSSIAN) -> None:
            super().__init__()
            self.plan = plan
            self.voices = voices
            self.model = model  # только для Ollama. Пусто: модель по умолчанию
            self.language = language

    def __init__(self, store: PlanStore) -> None:
        super().__init__(id="editor")
        self._store = store
        self._opened: Path | None = None  # файл, который можно перезаписать без вопросов
        self._initial: tuple[object, ...] = ()
        self._pending: Path | None = None
        self._files: dict[str, Path] = {}

    def compose(self) -> ComposeResult:
        with Vertical(id="library"):
            yield Label("Мои сценарии", classes="hint")
            yield OptionList(id="plans", markup=False)
            yield Button("+ Новый сценарий", id="plan-new", compact=True)
        with Vertical(id="workshop"):
            yield from self._compose_workshop()

    def _compose_workshop(self) -> ComposeResult:
        with Horizontal(id="plan-bar"):
            yield Label("Голоса")
            yield Select([(v.value, v) for v in Voices], value=Voices.LOCAL, allow_blank=False,
                         compact=True, id="voices")  # fmt: skip
            yield Select[str]([], prompt="Модель по умолчанию", compact=True, id="model")
            yield Select([(f"Отвечают: {x.label}", x) for x in Language], value=Language.RUSSIAN,
                         allow_blank=False, compact=True, id="language")
            yield Button("Сохранить", id="plan-save", compact=True, tooltip="Ctrl+S")
            yield Button("▶ Запустить", id="plan-run", compact=True, tooltip="F5")
        with Horizontal(id="plan-confirm"):
            yield Label("Сбросить изменения?")
            yield Button("Сбросить", id="plan-discard", compact=True)
            yield Button("Отмена", id="plan-cancel", compact=True)
        yield Static("", id="plan-message", markup=False)
        with VerticalScroll(id="plan-form"):
            with Horizontal(id="plan-grid"):
                with Vertical(classes="plan-column"):
                    with Vertical(classes="panel", id="plan-scene") as scene:
                        scene.border_title = "Сценарий"
                        yield Label("Название")
                        yield Input(id="plan-title", placeholder="Введите название", compact=True,
                                    max_length=80, select_on_focus=False)
                        yield Label("Исходное окружение")
                        yield TextArea(id="plan-premise", compact=True, placeholder="Что видят участники при входе?")
                        with Horizontal(classes="actions"):
                            yield Button("Готовые окружения…", id="plan-place", compact=True)
                    yield Rows("Участники", (Column("Имя", 16), Column("Роль, знания и цели")),
                               "+ Участник", id="plan-parts")
                    yield Rows("Предметы на старте", (Column("Имя", 16), Column("Описание предмета")),
                               "+ Предмет", id="plan-things", dialog=self._new_thing)
                with Vertical(classes="plan-column"):
                    yield Rows("События", (Column("Сек.", 8, digits=True), Column("Событие или команда")),
                               "+ Событие", id="plan-cues", hint="Время в секундах от начала сеанса")
                    with Vertical(classes="panel", id="plan-common") as common:
                        common.border_title = "Связь и голоса"
                        with Horizontal(classes="field"):
                            yield Label("Потолок связи")
                            yield Select(_LEVELS, allow_blank=False, id="plan-ceiling", compact=True)
                        with Horizontal(classes="field"):
                            yield Label("Запросов на голос")
                            yield Input(id="plan-limit", compact=True, restrict=r"[0-9]*", max_length=4,
                                        placeholder="По режиму голосов")
                            yield Label("Без предела", id="plan-no-limit")
                        yield Checkbox("Путь к Ковчегу", id="plan-ark", compact=True,
                                       tooltip="Участники могут узнать о Ковчеге и вскрыть его вдвоём на Q-4."
                                               " Вскрытый Ковчег завершает симуляцию")

    async def on_mount(self) -> None:
        await self.open()
        self._pending = next(iter(self._store.titles().values()), None)
        await self._discard()
        self.refresh_library()  # список нужен, даже если первый файл испорчен

    # --- черновик ---

    async def open(self, plan: Plan | None = None, path: Path | None = None) -> None:
        """Заполнить поля сценарием. Без него открывается пустой черновик."""
        self._opened = path
        title = self.query_one("#plan-title", Input)
        title.value = plan.title if plan else ""
        plan = plan or Plan()
        self.query_one("#plan-ceiling", Select).value = plan.ceiling
        self.query_one("#plan-limit", Input).value = "" if plan.limit is None else str(plan.limit)
        self.query_one("#plan-ark", Checkbox).value = plan.ark
        self.query_one("#plan-premise", TextArea).text = plan.premise
        await self.query_one("#plan-parts", Rows).load([(p.name, p.role) for p in plan.parts])
        await self.query_one("#plan-things", Rows).load([(t.name, t.look) for t in plan.things])
        await self.query_one("#plan-cues", Rows).load([(str(c.after), c.line) for c in plan.cues])
        self._initial = self._snapshot()
        self.query_one("#plan-form", VerticalScroll).scroll_home(animate=False)
        self._say("")

    def _snapshot(self) -> tuple[object, ...]:
        """Сравнивать можно и неполный черновик, пока Plan его не принимает."""
        return (
            self.query_one("#plan-title", Input).value,
            self.query_one("#plan-premise", TextArea).text,
            self.query_one("#plan-ceiling", Select).value,
            self.query_one("#plan-limit", Input).value,
            self.query_one("#plan-ark", Checkbox).value,
            *(rows.values for rows in self.query(Rows)),
        )

    def draft(self) -> Plan:
        """Собрать сценарий из полей. ``PlanError`` говорит, какое поле исправить."""
        limit = self.query_one("#plan-limit", Input).value
        return Plan(
            self.query_one("#plan-title", Input).value.strip(),
            tuple(Part(name, role) for name, role in self.query_one("#plan-parts", Rows).values),
            self.query_one("#plan-premise", TextArea).text.strip(),
            tuple(Thing(name, look) for name, look in self.query_one("#plan-things", Rows).values),
            tuple(Cue(int(after or 0), line) for after, line in self.query_one("#plan-cues", Rows).values),
            ceiling=int(str(self.query_one("#plan-ceiling", Select).value)),
            ark=self.query_one("#plan-ark", Checkbox).value,
            limit=int(limit) if limit else None,
        )

    def launch(self) -> None:
        """Проверить черновик и попросить приложение его запустить."""
        try:
            plan = self.draft()
        except PlanError as error:
            self._say(str(error), wrong=True)
        else:
            self._say("")
            self.post_message(self.Launch(plan, self._voices, self._model, self._language))

    def save(self) -> None:
        """Проверить черновик и сохранить. Чужой файл с тем же именем не затирается."""
        try:
            plan = self.draft()
            own = self._opened is not None and self._opened == self._store.path(plan.title)
            self._opened = self._store.save(plan, replace=own)
        except PlanError as error:
            self._say(str(error), wrong=True)
            return
        self._initial = self._snapshot()
        self.refresh_library()
        self._say(f"Сохранено в {self._opened}")

    # --- окружение и предметы ---

    def _new_thing(self) -> ThingDialog:
        things, parts = (self.query_one(rows, Rows).values for rows in ("#plan-things", "#plan-parts"))
        return ThingDialog(taken=[name for name, _ in things], subjects=[name for name, _ in parts])

    @on(Button.Pressed, "#plan-place")
    def _choose_place(self) -> None:
        self.app.push_screen(PlaceMenu(), self._fill_place)

    def _fill_place(self, premise: str | None) -> None:
        if premise:
            self.query_one("#plan-premise", TextArea).text = premise

    # --- голоса ---

    @property
    def _voices(self) -> Voices:
        return Voices(str(self.query_one("#voices", Select).value))

    @property
    def _model(self) -> str:
        chosen = self.query_one("#model", Select)
        return "" if self._voices is not Voices.OLLAMA or chosen.is_blank() else str(chosen.value)

    @property
    def _language(self) -> Language:
        return Language(str(self.query_one("#language", Select).value))

    @on(Select.Changed, "#voices")
    def _voices_changed(self) -> None:
        """Модель выбирают только для Ollama, и предела запросов у неё нет."""
        own = self._voices is Voices.OLLAMA
        if own or self.query_one("#model").display:
            self._say("")  # прежняя ошибка Ollama больше не относится к делу
        self.query_one("#model").display = self.query_one("#plan-no-limit").display = own
        self.query_one("#plan-limit").display = not own
        self.query_one("#language").display = self._voices is not Voices.LOCAL  # правила говорят только по-русски
        if own:
            self.run_worker(self._find_models(), group="models", exclusive=True)

    async def _find_models(self) -> None:
        """Список читается при каждом выборе Ollama: модель могли скачать только что."""
        try:
            found = await asyncio.to_thread(installed)
        except ModelError as error:
            self._say(str(error), wrong=True)
            return
        models, before = self.query_one("#model", Select), self._model
        models.set_options((f"{name}, {size / 1e9:.1f} ГБ", name) for name, size in found.items())
        if not found:
            self._say(f"В Ollama нет моделей. Скачайте: ollama pull {OLLAMA_MODELS['QWEN']}", wrong=True)
            return
        wanted = (before, *OLLAMA_MODELS.values(), *found)
        models.value = next(name for name in wanted if name in found)

    # --- окно ---

    def refresh_library(self) -> None:
        """Перечитать папку: файлы могли добавить и без конструктора."""
        plans = self.query_one("#plans", OptionList)
        self._files = self._store.titles()
        plans.clear_options()
        plans.add_options([Option(title, title) for title in self._files]
                          or [Option("Пока пусто", disabled=True)])
        opened = [index for index, path in enumerate(self._files.values()) if path == self._opened]
        plans.highlighted = opened[0] if opened else None

    def _say(self, text: str, *, wrong: bool = False) -> None:
        self.query_one("#plan-confirm").display = False
        message = self.query_one("#plan-message", Static)
        message.update(text)
        message.set_class(wrong, "wrong")
        message.display = bool(text)

    @on(OptionList.OptionSelected, "#plans")
    async def _pick(self, event: OptionList.OptionSelected) -> None:
        event.stop()
        await self._switch(self._files[event.option.id or ""])

    @on(Button.Pressed, "#plan-new")
    async def _new(self) -> None:
        await self._switch(None)

    async def _switch(self, chosen: Path | None) -> None:
        self._pending = chosen
        if self._snapshot() != self._initial:
            self._say("")
            self.query_one("#plan-confirm").display = True
            self.query_one("#plan-cancel").focus()
            return
        await self._discard()

    @on(Button.Pressed, "#plan-cancel")
    def _cancel(self) -> None:
        self._say("")
        self.query_one("#plan-title").focus()

    @on(Button.Pressed, "#plan-discard")
    async def _discard(self) -> None:
        chosen = self._pending
        try:
            await self.open(self._store.load(chosen) if chosen else None, chosen)
            self.refresh_library()
        except PlanError as error:
            self._say(str(error), wrong=True)

    @on(Button.Pressed, "#plan-run")
    def _run(self) -> None:
        self.launch()

    @on(Button.Pressed, "#plan-save")
    def _save(self) -> None:
        self.save()
