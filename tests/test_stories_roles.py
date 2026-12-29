import asyncio

import pytest

from fixtures.stories import STORIES


@pytest.mark.parametrize(
    ("votes", "ending"),
    [
        (("light", "light", "dark"), "Огни зажглись"),
        (("dark", "light", "dark"), "Берег остался тёмным"),
    ],
)
def test_shore_waits_for_all_and_resolves_majority(votes, ending):
    story = STORIES["shore"]()
    assert not story.tools("GUEST")
    for who, choice in zip(story.cast, votes, strict=True):
        assert story.outcome() is None
        tool, = story.tools(who)
        assert tool.name == "mark_shore"
        with pytest.raises(ValueError):
            tool.call({"choice": "other"})
        assert story.tools(who)
        tool.call({"choice": choice})
        assert not story.tools(who)
        with pytest.raises(ValueError):
            tool.call({"choice": "dark"})
    assert story.outcome().startswith(ending)
    assert STORIES["shore"]().outcome() is None


def test_shore_demo_gives_each_character_a_vote_and_a_line():
    story = STORIES["shore"]()
    for who in story.cast:
        (action, arguments), (speech, line) = story.demo(who)
        tool, = story.tools(who)
        assert action == tool.name
        tool.call(arguments)
        assert speech == "speak" and line["text"]
    assert story.outcome().startswith("Огни зажглись")


@pytest.mark.parametrize(("sent", "ending"), [
    (0, "не смог"), (1, "не смог"), (2, "Иду на свет"), (3, "Ответ потерян"), (4, "Ответ потерян"),
])
def test_council_requires_both_transmission_and_reception(sent, ending):
    story = STORIES["council"]()
    assert not story.tools("GUEST")
    for index, who in enumerate(story.cast):
        assert story.outcome() is None
        pulse, = story.tools(who)
        assert ("0110010" in pulse.description) == (who == "METATRON")
        assert ("2, 4 и 6" in pulse.description) == (who == "ENOCH")
        with pytest.raises(ValueError):
            pulse.call({"mode": "other"})
        pulse.call({"mode": "send" if index < sent else "listen"})
        assert not story.tools(who)
        with pytest.raises(ValueError):
            pulse.call({"mode": "listen"})
    assert ending in story.outcome()
    assert STORIES["council"]().outcome() is None


def test_council_demo_connects_everyone_in_one_round(capsys):
    from kenosis.play import play_session
    from kenosis.stage import Stage

    asyncio.run(play_session(STORIES["council"](), Stage(), 1, False, []))
    output = capsys.readouterr().out
    assert "Иду на свет" in output
    assert all(name in output for name in STORIES["council"].cast)
