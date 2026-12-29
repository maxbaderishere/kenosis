"""Сценарий симуляции, который настраивает ведущий: состав, обстановка, предметы и события.

Сценарий задаёт условия, а не исход. Реплик и решений за участников в нём нет.
Файл читает и правит человек, поэтому всё проверяется при создании ``Plan``.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from pathlib import Path

from kenosis.errors import NullSpaceError
from kenosis.matter import described
from kenosis.observe.names import NAMES, distinct
from kenosis.observe.ocean import Setting
from kenosis.qualia.terms import QLevel

MAX_PARTS = 12
MAX_TEXT = 1_000
LONGEST_WAIT = 24 * 60 * 60
MOST_REQUESTS = 1_000


class PlanError(ValueError):
    """Такой сценарий запустить нельзя. Текст объясняет, что исправить."""


@dataclass(frozen=True, slots=True)
class Part:
    """Участник. ``role``: кто он, чего хочет и что знает. Её читает только его модель."""

    name: str
    role: str = ""


@dataclass(frozen=True, slots=True)
class Thing:
    """Предмет, который стоит в океане до встречи."""

    name: str
    look: str


@dataclass(frozen=True, slots=True)
class Cue:
    """Через ``after`` секунд от начала: событие среды или команда ведущего со знаком /."""

    after: int
    line: str


@dataclass(frozen=True, slots=True)
class Plan:
    """Сценарий ведущего: с чего начинается симуляция. Чем она закончится, решают участники.

    ``parts`` — состав и роли, ``premise`` — обстановка, ``things`` — предметы на сцене, ``cues`` —
    события по времени, ``ceiling`` — потолок глубины, ``ark`` — есть ли в этом мире путь
    к Ковчегу. Вскрытый Ковчег завершает симуляцию.

    Сценарий проверяет себя при создании, поэтому ошибка в файле и ошибка в окне выглядят одинаково:
    ``PlanError`` с объяснением, что исправить.
    """

    title: str = "Без названия"
    parts: tuple[Part, ...] = tuple(Part(name) for name in NAMES)
    premise: str = ""
    things: tuple[Thing, ...] = ()
    cues: tuple[Cue, ...] = ()
    ceiling: int = int(QLevel.SENSORY)
    ark: bool = False
    limit: int | None = None  # запросов на голос. None: сколько задано режимом голосов

    def __post_init__(self) -> None:
        _text("Название", self.title, 80, required=True)
        _text("Обстановка", self.premise, MAX_TEXT)
        if not 1 <= len(self.parts) <= MAX_PARTS:
            raise PlanError(f"Нужно от 1 до {MAX_PARTS} участников")
        try:
            distinct(part.name for part in self.parts)
        except ValueError as error:
            raise PlanError(str(error)) from error
        for part in self.parts:
            _text(f"Роль «{part.name}»", part.role, MAX_TEXT)
        self._check_things()
        for cue in self.cues:
            _text("Событие", cue.line, MAX_TEXT, required=True)
            if not 0 <= cue.after <= LONGEST_WAIT:
                raise PlanError(f"Событие «{cue.line}»: время от 0 до {LONGEST_WAIT} секунд")
        if not QLevel.SEMANTIC <= self.ceiling <= QLevel.EMPATHIC:
            raise PlanError("Потолок глубины бывает от Q-0 до Q-4")
        if self.limit is not None and not 1 <= self.limit <= MOST_REQUESTS:
            raise PlanError(f"Предел запросов от 1 до {MOST_REQUESTS}, пустое поле — предел режима")

    def _check_things(self) -> None:
        known: set[str] = set()
        for thing in self.things:
            try:
                object_id, _ = described(thing.name, thing.look, self.names)
            except NullSpaceError as error:
                raise PlanError(f"Предмет «{thing.name}»: {error}") from error
            if object_id in known:
                raise PlanError(f"Предмет «{thing.name}» назван дважды")
            known.add(object_id)

    @property
    def names(self) -> tuple[str, ...]:
        """Имена участников по порядку."""
        return tuple(part.name for part in self.parts)

    @property
    def setting(self) -> Setting:
        """Та часть сценария, которая нужна каждому океану."""
        return Setting(
            " ".join(self.premise.split()), tuple((t.name, t.look) for t in self.things),
            {part.name: " ".join(part.role.split()) for part in self.parts if part.role.strip()},
        )  # fmt: skip

    def to_json(self) -> str:
        """Текст файла, который удобно править руками."""
        return json.dumps(asdict(self), ensure_ascii=False, indent=2) + "\n"

    @classmethod
    def from_json(cls, text: str) -> Plan:
        """Прочитать и проверить сценарий. Неизвестные поля считаются ошибкой."""
        try:
            raw = json.loads(text)
        except (ValueError, RecursionError) as error:
            raise PlanError(f"Это не JSON: {error}") from error
        fields = _record("Сценарий", raw, cls.__dataclass_fields__)
        for key, kind in (("parts", Part), ("things", Thing), ("cues", Cue)):
            if key in fields:
                rows = fields[key]
                if not isinstance(rows, list):
                    raise PlanError(f"Поле {key} должно быть списком")
                fields[key] = tuple(_build(kind, _record(key, row, kind.__dataclass_fields__)) for row in rows)
        plan = _build(cls, fields)
        assert isinstance(plan, cls)
        return plan


# Какого типа значение ждут от файла. Списки строк проверяются отдельно.
_KINDS: Mapping[str, tuple[type, ...]] = {
    "title": (str,), "premise": (str,), "name": (str,), "role": (str,), "look": (str,), "line": (str,),
    "after": (int,), "ceiling": (int,), "ark": (bool,), "limit": (int, type(None)),
}  # fmt: skip


def _record(where: str, raw: object, known: Mapping[str, object]) -> dict[str, object]:
    if not isinstance(raw, dict):
        raise PlanError(f"{where}: нужен объект с полями {', '.join(known)}")
    if extra := raw.keys() - known.keys():
        raise PlanError(f"{where}: неизвестные поля {', '.join(sorted(extra))}")
    for key, value in raw.items():
        kinds = _KINDS.get(key)
        if kinds and (not isinstance(value, kinds) or isinstance(value, bool) and bool not in kinds):
            raise PlanError(f"{where}: у поля {key} неверный тип")
    return dict(raw)


def _build(kind: type, fields: dict[str, object]) -> object:
    try:
        return kind(**fields)
    except TypeError as error:  # не хватает обязательного поля
        raise PlanError(f"Неполная запись: {error}") from error


def _text(what: str, value: str, longest: int, *, required: bool = False) -> None:
    if required and not value.strip():
        raise PlanError(f"{what}: пустое поле")
    if len(value) > longest:
        raise PlanError(f"{what}: длиннее {longest} знаков")


class PlanStore:
    """Сценарии ведущего: по файлу JSON на каждый."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def titles(self) -> dict[str, Path]:
        """Имя файла без расширения и путь. Содержимое проверяется при открытии."""
        return {path.stem: path for path in sorted(self._folder.glob("*.json"))}

    def load(self, path: Path) -> Plan:
        """Открыть сценарий. Нечитаемый файл завершается ``PlanError``."""
        try:
            return Plan.from_json(path.read_text(encoding="utf-8-sig"))
        except (OSError, UnicodeDecodeError) as error:
            raise PlanError(f"Не удалось прочитать {path}: {error}") from error

    def path(self, title: str) -> Path:
        """Где лежит сценарий с таким названием."""
        stem = re.sub(r"[^\w-]+", "-", title.strip()).strip("-_")
        if not stem:
            raise PlanError("В названии нужны буквы или цифры")
        return self._folder / f"{stem}.json"

    def save(self, plan: Plan, *, replace: bool = False) -> Path:
        """Записать сценарий. Чужой файл с тем же именем без ``replace`` не затирается."""
        path = self.path(plan.title)
        if path.exists() and not replace:
            raise PlanError(f"Файл {path.name} уже есть. Откройте его или измените название")
        try:
            self._folder.mkdir(parents=True, exist_ok=True)
            draft = path.with_suffix(".tmp")
            draft.write_text(plan.to_json(), encoding="utf-8")
            draft.replace(path)  # прерванная запись не испортит прежний файл
        except OSError as error:
            raise PlanError(f"Не удалось сохранить {path}: {error}") from error
        return path
