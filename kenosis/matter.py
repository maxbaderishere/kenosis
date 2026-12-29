"""Материя Нулевого пространства: что участник может создать и чего создать нельзя.

Предмет принадлежит одному экземпляру сцены. У него есть имя, вид и версия, но нет
голоса, памяти и Ковчега. Он ничего не чувствует и чужих ощущений не передаёт: для
них нужен договор QUALIA. Наружу и в следующий океан предмет не попадает.

Законы общие для людей, локальных правил и языковых моделей. Проверяется то, что можно
проверить: имя, вид, число предметов и версия. Смысла описания движок не понимает,
поэтому описание остаётся описанием и мир само не меняет.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from kenosis.errors import NotAnObject, NullSpaceError, ObjectLimit, SpaceError
from kenosis.parokhet import Layer, require_representable
from kenosis.space import NullSpace, SceneEvent, SceneObject

PREFIX = "obj/"  # отделяет созданное от основы сцены и от служебных меток событий
MAX_NAME = 40
MAX_LOOK = 200
MAX_HELD = 5  # столько предметов один участник удерживает одновременно

_ARK = re.compile(r"\b(?:ковчег\w*|парохет\w*|ark|parokhet|l[ωΩ])\b", re.IGNORECASE)
_ENVIRONMENT = frozenset({"среда", "вода", "океан", "белый океан", "завеса", "нулевое пространство"})


def thing_id(name: str) -> str:
    """Имя предмета в сцене. Регистр и лишние пробелы не различаются."""
    words = " ".join(name.strip(" «»\"'`.").split()).casefold()
    if not words or len(words) > MAX_NAME or not all(c.isalnum() or c in "-_ " for c in words):
        raise SpaceError(f"имя предмета «{words}» не подходит: нужны буквы, цифры, дефис, до {MAX_NAME} знаков")
    return PREFIX + words.replace(" ", "_")


def thing_name(object_id: str) -> str:
    """Имя предмета, каким его видит человек."""
    return object_id.removeprefix(PREFIX).replace("_", " ")


def is_thing(object_id: str) -> bool:
    """Предмет ли это, а не основа сцены вроде воды."""
    return object_id.startswith(PREFIX)


def is_deed(event: SceneEvent) -> bool:
    """Предмет создали, изменили или развоплотили."""
    return event.event_id.startswith(PREFIX)


def described(name: str, look: str, subjects: Iterable[str] = ()) -> tuple[str, str]:
    """Проверить предмет по законам среды. Вернуть его имя в сцене и вид.

    ``subjects``: имена, которые принадлежат субъектам.
    """
    object_id = thing_id(name)
    shown = "".join(c for c in " ".join(look.split()) if c.isprintable()).strip()
    if quoted := re.fullmatch(r"«([^«»]*)»|\"([^\"]*)\"", shown):  # кавычки вокруг всего вида лишние
        shown = (quoted[1] or quoted[2] or "").strip()
    if not shown:
        raise SpaceError("не сказано, как предмет выглядит")
    if len(shown) > MAX_LOOK:
        raise SpaceError(f"вид предмета длиннее {MAX_LOOK} знаков")
    title = thing_name(object_id)
    if _ARK.search(title) or _ARK.search(shown):
        require_representable(Layer.ARK)
    if title in {who.casefold().replace("_", " ") for who in subjects}:
        raise NotAnObject(f"{title} — субъект, предметом его не создать", about=title)
    if title in _ENVIRONMENT:
        raise NotAnObject(f"{title} — сама среда, а не предмет в ней", about=title)
    return object_id, shown


class Matter:
    """Предметы одного экземпляра сцены и законы, по которым они появляются.

    Участник может создать предмет, изменить любой и развоплотить только свой. После его ухода
    предмет остаётся. Субъекта, саму среду и содержание Ковчега материализовать нельзя.

    ``look_around`` запоминает версии, которые участник увидел, и дальше он действует, опираясь на
    них. Если предмет изменил кто-то другой, будет ``StaleVersion``, а не тихая перезапись.

    Ведущий ставит, правит и убирает предметы снаружи (``add``, ``edit``, ``remove``). Для него
    законы описания те же, но предел числа предметов и право создателя не действуют.
    """

    def __init__(self, space: NullSpace, subjects: Iterable[str]) -> None:
        self._space = space
        self._subjects = subjects  # живой список: в сцену входят и новички
        self._seen: dict[str, dict[str, int]] = {}  # какие версии видел каждый

    def place(self, name: str, look: str) -> None:
        """Поставить предмет среды до начала встречи."""
        self._space.put(*described(name, look, self._subjects))

    def add(self, name: str, look: str) -> SceneEvent:
        """Ведущий ставит предмет в уже идущую сцену."""
        object_id, shown = described(name, look, self._subjects)
        self._space.put(object_id, shown)
        return self._space.inject(f"Появляется предмет «{thing_name(object_id)}»: {shown}")

    def edit(self, name: str, look: str) -> SceneEvent:
        """Ведущий меняет вид любого предмета. Участники видят это как событие среды."""
        object_id, shown = described(name, look, self._subjects)
        return self._space.revise(object_id, shown, f"Теперь «{thing_name(object_id)}»: {shown}")

    def remove(self, name: str) -> SceneEvent:
        """Ведущий убирает любой предмет. История его версий сохраняется."""
        object_id = thing_id(name)
        return self._space.revise(object_id, None, f"Исчезает предмет «{thing_name(object_id)}».")

    @property
    def things(self) -> tuple[SceneObject, ...]:
        """Все предметы сцены, кроме её основы."""
        return tuple(o for o in self._space.objects if is_thing(o.object_id))

    def look_around(self, who: str) -> tuple[SceneObject, ...]:
        """Предметы, которые участник видит сейчас. Дальше он действует, опираясь на эти версии."""
        found = tuple(o for o in self._space.visible(who) if is_thing(o.object_id))
        self._seen[who] = {o.object_id: o.version for o in found}
        return found

    def create(self, who: str, name: str, look: str) -> SceneEvent:
        """Создать предмет от имени участника, если законы и предел это позволяют."""
        object_id, shown = self._lawful(who, name, look)
        if sum(o.maker == who for o in self.things) >= MAX_HELD:
            raise self._space.refused(ObjectLimit(
                f"ты уже удерживаешь {MAX_HELD} предметов, сначала убери один из них", audience=[who]
            ))  # fmt: skip
        return self._space.materialize(who, object_id, shown, f"создаёт предмет «{thing_name(object_id)}»: {shown}")

    def change(self, who: str, name: str, look: str) -> SceneEvent:
        """Изменить вид предмета. Менять можно и чужой: сцена общая."""
        object_id, shown = self._lawful(who, name, look)
        event = self._space.change(who, object_id, self._version(who, object_id), shown,
                                   f"меняет предмет «{thing_name(object_id)}»: {shown}")
        self._seen.setdefault(who, {})[object_id] = self._space.look(who, object_id).version
        return event

    def dissolve(self, who: str, name: str) -> SceneEvent:
        """Развоплотить свой предмет. Чужой убрать нельзя."""
        object_id = thing_id(name)
        return self._space.dissolve(who, object_id, self._version(who, object_id),
                                    f"убирает предмет «{thing_name(object_id)}»")

    def _lawful(self, who: str, name: str, look: str) -> tuple[str, str]:
        try:
            return described(name, look, self._subjects)
        except NullSpaceError as refusal:
            refusal.audience = frozenset({who})
            raise self._space.refused(refusal)

    def _version(self, who: str, object_id: str) -> int:
        """Версия, которую участник видел. Незнакомый предмет он видит впервые."""
        known = self._seen.get(who, {}).get(object_id)
        return self._space.look(who, object_id).version if known is None else known
