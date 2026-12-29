"""Личность оболочки: ядро, приоритеты, воспоминания и выбор после встречи."""

import ast
from pathlib import Path

import pytest

import kenosis.personality
from kenosis.personality import (
    MEMORY_LIMIT, WEIGHT_MAX, WEIGHT_MIN, WEIGHT_STEP, Choice, Core, Direction, Meeting, Personality,
    Priorities, Recollection, Shift, WrongChoice,
)  # fmt: skip

CORE = Core("PROVIDENCE", "Удерживает настоящее")


def night(name: str, count: int = 3) -> Meeting:
    return Meeting(name, tuple(Recollection(f"{name}/{i}", f"{name}, событие {i}") for i in range(count)))


def person(memories: int = 0, **weights: int) -> Personality:
    return Personality(CORE, weights or {"medical": 10, "promise": 6}, night("прежде", memories).events)


def state(who: Personality) -> tuple[object, ...]:
    return who.core, dict(who.priorities), who.memories


def test_choice_changes_memories_and_one_priority():
    who = person()
    change = who.after_meeting(night("ночь"), Choice(
        remember=("ночь/2", "ночь/0"), shift=Shift("promise", Direction.UP, because="ночь/0")))
    assert [m.key for m in who.memories] == ["ночь/0", "ночь/2"]  # порядок событий, а не выбора
    assert who.priorities == {"medical": 10, "promise": 6 + WEIGHT_STEP}
    assert change.before == {"medical": 10, "promise": 6} and change.after == who.priorities
    assert [m.key for m in change.passed] == ["ночь/1"] and change.forgotten == ()


def test_core_and_snapshots_cannot_be_changed():
    who = person(1)
    with pytest.raises(AttributeError):
        who.core.character = "другой"
    with pytest.raises(AttributeError):
        who.core = Core("LUCIFER", "")
    with pytest.raises(TypeError):
        who.priorities["medical"] = 1
    weights = {"medical": 10}
    copied = Priorities(weights)
    weights["medical"] = 1
    assert copied["medical"] == 10
    before = who.priorities
    who.after_meeting(night("ночь"), Choice(shift=Shift("medical", Direction.DOWN, "прежде/0")))
    assert before["medical"] == 10  # прочитанное раньше остаётся снимком


def test_full_memory_needs_a_sacrifice():
    who = person(MEMORY_LIMIT)
    change = who.after_meeting(night("ночь"), Choice(remember=("ночь/1",), forget=("прежде/3",)))
    assert len(who.memories) == MEMORY_LIMIT
    assert [m.text for m in change.forgotten] == ["прежде, событие 3"]
    assert who.memories[-1].text == "ночь, событие 1"


@pytest.mark.parametrize("choice", [
    Choice(remember=("ночь/1",)),  # места нет, а забыть нечего не предложено
    Choice(remember=("ночь/9",), forget=("прежде/0",)),  # такого на встрече не было
    Choice(remember=("ночь/1",), forget=("ночь/2",)),
    Choice(remember=("ночь/1", "ночь/1"), forget=("прежде/0", "прежде/1")),
    Choice(remember=("ночь/1", "ночь/2"), forget=("прежде/0", "прежде/0")),
    Choice(remember=("ночь/1",), forget=("прежде/0",), shift=Shift("fame", Direction.UP, "ночь/1")),
    # причина сдвига должна остаться в памяти
    Choice(remember=("ночь/1",), forget=("прежде/0",), shift=Shift("medical", Direction.UP, "прежде/0")),
    Choice(remember=("ночь/1",), forget=("прежде/0",), shift=Shift("medical", Direction.UP, "ночь/2")),
])
def test_wrong_choice_changes_nothing(choice):
    who = person(MEMORY_LIMIT)
    before = state(who)
    with pytest.raises(WrongChoice):
        who.after_meeting(night("ночь"), choice)
    assert state(who) == before
    # Та же встреча после ошибки остаётся доступной.
    who.after_meeting(night("ночь"), Choice(remember=("ночь/1",), forget=("прежде/0",)))


def test_model_decides_how_much_to_forget():
    who = person(MEMORY_LIMIT)
    who.after_meeting(night("ночь"), Choice(("ночь/1",), ("прежде/0", "прежде/1", "прежде/2")))
    assert len(who.memories) == MEMORY_LIMIT - 2
    who.after_meeting(night("утро"), Choice(forget=tuple(m.key for m in who.memories)))
    assert who.memories == ()  # забыть можно и всё, даже если нового нет


def test_more_than_the_limit_cannot_be_remembered_at_once():
    meeting = night("ночь", MEMORY_LIMIT + 1)
    who = person(2)
    with pytest.raises(WrongChoice):
        who.after_meeting(meeting, Choice(tuple(e.key for e in meeting.events), ("прежде/0", "прежде/1")))
    assert len(who.memories) == 2


@pytest.mark.parametrize(("edge", "direction"), [(WEIGHT_MAX, Direction.UP), (WEIGHT_MIN, Direction.DOWN)])
def test_priority_stops_at_the_edge(edge, direction):
    who = person(1, medical=edge, promise=6)
    with pytest.raises(WrongChoice):
        who.after_meeting(night("ночь"), Choice(("ночь/0",), shift=Shift("medical", direction, "ночь/0")))
    assert who.priorities["medical"] == edge and len(who.memories) == 1


def test_one_meeting_is_lived_once():
    who = person()
    who.after_meeting(night("ночь"), Choice())
    with pytest.raises(ValueError):
        who.after_meeting(night("ночь"), Choice(("ночь/0",)))
    assert who.memories == ()


def test_reason_may_be_an_older_memory():
    who = person(1)
    who.after_meeting(night("ночь"), Choice(shift=Shift("medical", Direction.DOWN, "прежде/0")))
    assert who.priorities["medical"] == 10 - WEIGHT_STEP


def test_priorities_are_ready_for_dividing_and_comparing():
    priorities = Priorities({"medical": 10, "promise": 6})
    assert priorities.shares == {"medical": 0.625, "promise": 0.375}
    assert Priorities({}).shares == {}


def test_what_the_model_is_told():
    assert person(1).lines() == ("Твои приоритеты: medical 10, promise 6.", "Ты помнишь: прежде, событие 0")
    assert Personality(CORE).lines() == ()


def test_supervisor_lines_keep_what_was_forgotten():
    change = person(MEMORY_LIMIT).after_meeting(night("ночь", 2), Choice(
        ("ночь/1",), ("прежде/3",), Shift("medical", Direction.DOWN, "ночь/1")))
    text = "\n".join(change.lines())
    assert all(part in text for part in ("прежде, событие 3", "ночь, событие 0", "10 → 9", "ночь/1"))


@pytest.mark.parametrize("build", [
    lambda: Priorities({"medical": WEIGHT_MAX + 1}),
    lambda: Priorities({"medical": 0.5}),
    lambda: Priorities({" ": 5}),
    lambda: person(MEMORY_LIMIT + 1),
    lambda: Meeting(" ", ()),
    lambda: Meeting("ночь", (Recollection("1", "а"), Recollection("1", "б"))),
    lambda: Recollection("1", " "),
])
def test_impossible_personality_is_not_created(build):
    with pytest.raises(ValueError):
        build()


def test_personality_knows_nothing_about_the_world():
    tree = ast.parse(Path(kenosis.personality.__file__).read_text(encoding="utf-8"))
    imported = {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    assert not any(name.startswith("kenosis") for name in imported)
