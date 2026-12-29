"""Общая мысль на Q-4: авторство теряют близкие личности, а не похожие слова."""

import asyncio

import pytest

from kenosis.clocks import WorldTime
from kenosis.observe.opening import VEIL_HOLDS_ABOVE
from kenosis.observe.thought import Experience, SharedThought, closeness
from kenosis.personality import MEMORY_LIMIT, Core, Personality, Recollection
from kenosis.qualia.koinonia import SEPARABLE_MARGIN

SHORE = Recollection("берег", "Мы ждали ответа у тёмной воды")
LIGHT = Recollection("маяк", "Маяк погас раньше рассвета")
NAMES = ("Альфа", "Бета", "Гамма", "Дельта", "Эпсилон")
NONSENSE = "фырк бурумбум зюзя карамба"


def person(name="Альфа", *memories, **priorities):
    return Experience(Personality(Core(name, "Характер"), priorities, memories))


def own(name, count):
    """Воспоминания, которых нет ни у кого другого."""
    return [Recollection(f"{name}/{i}", f"Личное событие номер {i} у {name}") for i in range(count)]


def talk(people, *lines):
    """Продолжать мысль строками «кто, что». Вернуть мысль и запас авторства после каждой."""
    async def scene():
        thought = SharedThought(people, WorldTime())
        margins = []
        for who, text in lines:
            await thought.extend(who, text)
            margins.append(thought.margin)
        return thought, margins

    return asyncio.run(scene())


def rounds(people, text, count):
    return [(who, text) for _ in range(count) for who in people]


def close_people(names=NAMES[:2], **priorities):
    return {name: person(name, SHORE, LIGHT, **priorities) for name in names}


# --- близость личностей ---


def test_closeness_grows_with_common_past_and_ignores_similar_words():
    a = person("А", SHORE, LIGHT)
    assert closeness(a, person("Б", SHORE, LIGHT)) == 1
    assert 0 < closeness(a, person("Б", SHORE)) < 1
    assert closeness(a, person("Б", Recollection("другое", SHORE.text))) == 0  # слова те же, событие другое
    assert closeness(a, person("Б")) == closeness(person("А"), person("Б")) == 0


def test_different_priorities_keep_people_apart_but_missing_ones_do_not():
    def both(mine, theirs):
        return closeness(person("А", SHORE, **mine), person("Б", SHORE, **theirs))

    same, shifted = both(dict(a=10, b=6), dict(a=10, b=6)), both(dict(a=10, b=6), dict(a=6, b=10))
    alien = both(dict(a=10), dict(z=10))
    assert 1 == same > shifted > alien > 0
    assert both({}, {}) == both(dict(a=10), {}) == 1  # сравнивать нечего
    assert both(dict(a=10), dict(z=3)) == both(dict(z=3), dict(a=10))


def test_equal_priorities_alone_make_nobody_close():
    assert closeness(person("А", *own("А", 3), a=1), person("Б", *own("Б", 3), a=1)) == 0


def test_lived_episode_becomes_common_and_the_oldest_gives_way():
    a, b = person("А"), person("Б")
    for i in range(MEMORY_LIMIT + 1):
        for one in (a, b):
            one.live(Recollection(f"акт/{i}", f"эпизод {i}"))
    assert closeness(a, b) == 1 and len(a.memories) == MEMORY_LIMIT
    assert a.memories[0].key == "акт/1" and a.personality.memories == ()


# --- бессмыслица и мысль ---


@pytest.mark.parametrize("text", [NONSENSE, "кто сейчас продолжает общую мысль", "", "вода", "!!!"])
@pytest.mark.parametrize("count", [2, 3, 5])
def test_nonsense_does_not_dissolve_even_the_closest(text, count):
    people = close_people(NAMES[:count], a=10)
    thought, margins = talk(people, *rounds(people, text, 12))
    assert thought.separable and min(margins) > VEIL_HOLDS_ABOVE


@pytest.mark.parametrize("count", [2, 3, 5])
def test_the_same_number_of_real_thoughts_does(count):
    people = close_people(NAMES[:count], a=10)
    thought, margins = talk(people, *rounds(people, "мы ждали ответа у воды", 12))
    assert not thought.separable and margins[-1] < SEPARABLE_MARGIN


@pytest.mark.parametrize("count", [2, 3, 5])
def test_nonsense_moves_the_close_away_from_unity(count):
    """Сначала окно, затем бессмыслица: до Q-5 она не дотолкает."""
    people = close_people(NAMES[:count])
    real, _ = talk(people, *rounds(people, SHORE.text, 1))
    thought, margins = talk(people, *rounds(people, SHORE.text, 1), *rounds(people, NONSENSE, 10))
    assert thought.separable and margins[-1] > real.margin


def test_real_thought_of_strangers_keeps_them_distinct():
    people = {name: person(name, *own(name, 3)) for name in NAMES[:2]}
    thought, margins = talk(people, *[(who, f"личное событие номер {i % 3}") for i in range(12) for who in people])
    assert thought.separable and min(margins) > VEIL_HOLDS_ABOVE


def test_thought_about_a_private_past_is_not_common():
    people = {name: person(name, SHORE, *own(name, 1)) for name in NAMES[:2]}
    _, private = talk(people, *rounds(people, "личное событие номер ноль", 6))
    _, common = talk(people, *rounds(people, SHORE.text, 6))
    assert min(private) > VEIL_HOLDS_ABOVE and private[-1] > common[-1]


def test_common_past_is_recognised_only_after_someone_else_named_it():
    people = close_people()
    first, margins = talk(people, *[("Альфа", SHORE.text)] * 6)
    assert first.separable and min(margins) > VEIL_HOLDS_ABOVE  # один сам с собой не сливается


# --- окно вскрытия ---


@pytest.mark.parametrize("count", [2, 3, 5])
def test_window_is_reached_before_unity_and_leaves_time_to_decide(count):
    people = close_people(NAMES[:count])
    _, margins = talk(people, *rounds(people, SHORE.text, 6))
    inside = [SEPARABLE_MARGIN <= margin <= VEIL_HOLDS_ABOVE for margin in margins]
    assert sum(inside) >= 2 and inside[1]  # достаточно по одной мысли от двоих


@pytest.mark.parametrize("count", [3, 5])
def test_silent_others_do_not_close_the_window_for_two(count):
    people = close_people(NAMES[:count])
    _, margins = talk(people, *rounds(NAMES[:2], SHORE.text, 2))
    assert all(SEPARABLE_MARGIN <= margin <= VEIL_HOLDS_ABOVE for margin in margins[1:])


def test_babbling_third_does_not_push_two_into_unity():
    people = close_people(NAMES[:3])
    lines = [*rounds(NAMES[:2], SHORE.text, 1), ("Альфа", SHORE.text)]
    before = talk(people, *lines)[0].margin
    thought, margins = talk(people, *lines, *[("Гамма", NONSENSE)] * 10)
    assert thought.separable and before < margins[-1]


def test_closer_people_have_a_smaller_margin():
    def after(private):
        people = {name: person(name, SHORE, *own(name, private)) for name in NAMES[:2]}
        return talk(people, *rounds(people, SHORE.text, 1))[1][-1]

    margins = [after(private) for private in range(4)]
    assert margins == sorted(margins) and len(set(margins)) == 4


def test_different_interests_give_more_time_before_unity():
    def before_unity(theirs):
        people = {"П": person("П", SHORE, LIGHT, medical=10, promise=6), "М": person("М", SHORE, LIGHT, **theirs)}
        _, margins = talk(people, *rounds(people, SHORE.text, 12))
        return next(i for i, margin in enumerate(margins) if margin < SEPARABLE_MARGIN)

    assert before_unity(dict(love=10, suffering=10)) > before_unity(dict(medical=10, promise=6)) >= 3


@pytest.mark.parametrize("count", [2, 3, 4])
def test_anyone_with_a_common_past_may_reach_unity_whatever_they_care_about(count):
    people = {name: person(name, SHORE, LIGHT, **{name: 20}) for name in NAMES[:count]}
    assert not talk(people, *rounds(people, SHORE.text, 12))[0].separable


def test_equal_priorities_without_a_common_past_never_reach_unity():
    people = {name: person(name, Recollection(name, SHORE.text), love=10) for name in NAMES[:2]}
    thought, margins = talk(people, *rounds(people, SHORE.text, 12))
    assert thought.separable and min(margins) > VEIL_HOLDS_ABOVE


@pytest.mark.parametrize("count", [2, 3, 5, 12])
def test_overwhelmed_people_lose_authorship_whoever_they_are(count):
    async def scene(people):
        thought = SharedThought(people, WorldTime())
        await thought.overwhelm()
        return thought.separable

    names = [f"Имя{i}" for i in range(count)]
    assert not asyncio.run(scene({name: person(name) for name in names}))
    assert not asyncio.run(scene({name: person(name, *own(name, 7), **{f"p{name}": 20}) for name in names}))
