import pytest

from kenosis.stories import STORIES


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
