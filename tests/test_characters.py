"""Личные действия доступны только своей роли и хранятся в её экземпляре."""

import pytest

from kenosis.characters import CHARACTERS, ProvidenceCharacter
from kenosis.city.factions import SERVICES
from kenosis.personality import Choice, Direction, Meeting, Recollection, Shift
from kenosis.providence.core import Occasion
from kenosis.providence.tehom import Rise, Situation
from kenosis.roles import Tool
from kenosis.subject import Subject


def personal(name: str) -> dict[str, Tool]:
    character = CHARACTERS[name](Subject(name))
    return {tool.name: tool for tool in character.tools()}


def test_personal_tools_are_distinct() -> None:
    assert set(CHARACTERS) == {"PROVIDENCE", "LUCIFER", "METATRON", "ENOCH"}
    seen = {"speak", "silence", "remember", "recall"}
    for name in CHARACTERS:
        tools = personal(name)
        assert tools and seen.isdisjoint(tools)
        seen.update(tools)


def raised(context: str, cars: int, medical: int, promised: int) -> tuple[Rise, Occasion]:
    return Rise(Situation(context, cars, medical, promised), ()), Occasion(0.95, 22, cars)


def test_providence_decides_and_remembers_only_her_own_cases() -> None:
    her = ProvidenceCharacter(Subject("PROVIDENCE"))
    assert "decide" not in {tool.name for tool in her.tools()}  # решать пока нечего
    her.face(*raised("вечер", 1, 1, 1))
    tools = {tool.name: tool for tool in her.tools()}
    assert set(tools["decide"].parameters) == {"context"}  # числа даёт мир
    assert "машин 1, медицинских заявок 1, обещаний 1" in tools["decide"].description
    query = {"context": "вечер"}
    assert "не помню" in tools["recall_decision"].call(query)
    result = tools["decide"].call(query)
    assert "нарушено 1" in result
    with pytest.raises(ValueError):
        tools["decide"].call(query)
    with pytest.raises(ValueError):
        her.face(*raised("вечер", 1, 1, 1))
    assert tools["recall_decision"].call(query) == result
    assert "не помню" in personal("PROVIDENCE")["recall_decision"].call(query)
    assert "Неизвестно" in tools["search_seal"].call({"query": "четыре звезды"})


def test_decision_follows_priorities_and_does_not_rewrite_them() -> None:
    her = ProvidenceCharacter(Subject("PROVIDENCE"))
    her.face(*raised("вечер", 4, 4, 4))
    before = dict(her.personality.priorities)
    first = her.decide("вечер")
    assert her.personality.priorities == before
    night = Meeting("ночь", (Recollection("ночь/1", "Обещание сдержали"),))
    her.personality.after_meeting(night, Choice(("ночь/1",), shift=Shift("medical", Direction.DOWN, "ночь/1")))
    her.face(*raised("завтра", 4, 4, 4))
    assert "нарушено 3" in first and "нарушено 2" in her.decide("завтра")


def test_world_raises_only_real_conflicts() -> None:
    her = ProvidenceCharacter(Subject("PROVIDENCE"))
    with pytest.raises(ValueError):
        her.face(*raised("тихо", 3, 1, 2))
    her.face(*raised("вечер", 1, 1, 1))
    with pytest.raises(ValueError):
        her.face(*raised("вечер", 1, 2, 2))
    with pytest.raises(ValueError):
        her.decide("другой")


def test_personality_belongs_to_the_shell_and_may_outlive_a_scene() -> None:
    first, second = ProvidenceCharacter(Subject("P")), ProvidenceCharacter(Subject("P"))
    assert first.personality is not second.personality
    assert first.personality.core == second.personality.core
    assert ProvidenceCharacter(Subject("P"), first.personality).personality is first.personality
    assert first.providence.personality is first.personality


def test_lucifer_tests_alternatives_without_proving_identity() -> None:
    tools = personal("LUCIFER")
    result = tools["compare_transfer"].call({"old_end": "5", "new_start": "4"})
    assert "непрерывная цепь" in result and "двое" in result
    possible = tools["hypotheses"].call(dict(duplicate="нет", later="да", persists="да", goal="?"))
    assert "дубликат" not in possible
    assert "отдельный субъект" in possible and "без доказательства" in possible


def test_metatron_keeps_the_original_voices_distinct() -> None:
    tools = personal("METATRON")
    result = tools["check_impact"].call(dict(affected="VII, Енох, Жуан", heard="VII, енох"))
    assert "ЖУАН" in result and "ЕНОХ" not in result
    malum = tools["soul_seconds"].call(dict(observers="144", seconds="60", registered="8700"))
    assert "8640" in malum and "+60" in malum


@pytest.mark.parametrize("role", CHARACTERS)
def test_every_priority_has_a_service_and_is_explained_by_the_character(role: str) -> None:
    personality = CHARACTERS[role](Subject(role)).personality
    assert len(personality.priorities) == 4
    assert set(personality.priorities) == {service.priority for service in SERVICES[role]}
    assert all(name in personality.core.character for name in personality.priorities)


def test_priorities_of_different_characters_do_not_repeat() -> None:
    names = [name for role in CHARACTERS for name in CHARACTERS[role].priorities]
    assert len(names) == len(set(names))


def test_enoch_compares_intervals() -> None:
    period = personal("ENOCH")["check_period"]
    assert period.call(dict(first="2", second="5", third="8")).endswith("равны 3.")
    assert period.call(dict(first="2", second="5", third="9")).endswith("3 и 4.")


@pytest.mark.parametrize(("role", "tool", "arguments"), [
    ("ENOCH", "check_period", dict(first="2", second="5", third="4")),
    ("PROVIDENCE", "recall_decision", dict(context=" ")),
    ("LUCIFER", "hypotheses", dict(duplicate="да", later="?", persists="?", goal="может быть")),
    ("METATRON", "soul_seconds", dict(observers="144", seconds="-1", registered="8700")),
])
def test_invalid_arguments(role: str, tool: str, arguments: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        personal(role)[tool].call(arguments)
