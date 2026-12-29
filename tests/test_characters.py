"""Личные действия доступны только своей роли и хранятся в её экземпляре."""

import pytest

from kenosis.characters import CHARACTERS
from kenosis.roles import Tool
from kenosis.subject import Subject


def personal(name: str) -> dict[str, Tool]:
    character = CHARACTERS[name](Subject(name))
    return {tool.name: tool for tool in character.tools()}


def test_personal_tools_are_distinct() -> None:
    assert set(CHARACTERS) == {"PROVIDENCE", "LUCIFER", "METATRON", "GABRIEL", "ENOCH"}
    seen = {"speak", "silence", "remember", "recall"}
    for name in CHARACTERS:
        tools = personal(name)
        assert tools and seen.isdisjoint(tools)
        seen.update(tools)


def test_providence_decides_and_remembers_only_her_own_cases() -> None:
    tools = personal("PROVIDENCE")
    case = dict(context="вечер", cars="1", medical="1", promised="1", priority="medical")
    result = tools["decide"].call(case)
    assert "нарушено 1" in result
    with pytest.raises(ValueError):
        tools["decide"].call(dict(case, priority="promise"))
    query = {"context": "вечер"}
    assert tools["recall_decision"].call(query) == result
    assert "не помню" in personal("PROVIDENCE")["recall_decision"].call(query)
    alternative = tools["decide"].call(dict(case, priority="promise", context="завтра"))
    assert "нарушено 0" in alternative
    assert "Неизвестно" in tools["search_seal"].call({"query": "четыре звезды"})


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


def test_gabriel_counts_flashes_and_enoch_compares_intervals() -> None:
    flashes = personal("GABRIEL")["count_flashes"]
    assert flashes.call({"samples": "0110010"}).endswith("2.")
    assert flashes.call({"samples": "111"}).endswith("1.")
    period = personal("ENOCH")["check_period"]
    assert period.call(dict(first="2", second="5", third="8")).endswith("равны 3.")
    assert period.call(dict(first="2", second="5", third="9")).endswith("3 и 4.")


@pytest.mark.parametrize(("role", "tool", "arguments"), [
    ("GABRIEL", "count_flashes", dict(samples="11?01")),
    ("ENOCH", "check_period", dict(first="2", second="5", third="4")),
    ("PROVIDENCE", "decide", dict(context="x", cars="5", medical="3", promised="3", priority="medical")),
    ("LUCIFER", "hypotheses", dict(duplicate="да", later="?", persists="?", goal="может быть")),
    ("METATRON", "soul_seconds", dict(observers="144", seconds="-1", registered="8700")),
])
def test_invalid_arguments(role: str, tool: str, arguments: dict[str, str]) -> None:
    with pytest.raises(ValueError):
        personal(role)[tool].call(arguments)
