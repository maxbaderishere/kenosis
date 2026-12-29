"""Глубина связи между голосами: согласие, потолок, принуждение и Q-5."""

import asyncio

import pytest

from kenosis.cli import main
from kenosis.clocks import run_virtual
from kenosis.errors import TermsError
from kenosis.learning.sensorium import learned_sensorium
from kenosis.null_journal import NullJournal
from kenosis.observe.bond import Bond
from kenosis.observe.demo import Demo
from kenosis.observe.depth import bench, parse_level
from kenosis.observe.director import Director
from kenosis.observe.names import NAMES
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.personality import Core, Personality, Recollection
from kenosis.qualia.adapter import PlainSensorium
from kenosis.qualia.journal import Consented, Imposed
from kenosis.qualia.terms import QLevel
from kenosis.stage import Stage

A, B, C = "Альфа", "Бета", "Гамма"


class Silent:
    async def respond(self, history):
        return None


class Room:
    """Океан, где решения голосов принимает тест, а не модель."""

    def __init__(self, names=NAMES, ceiling=QLevel.EMPATHIC, **options):
        self.output = []
        self.session = Observation(Stage(self.output.append), [Silent() for _ in names],
                                   names=names, ceiling=ceiling, **options)
        self.director = Director(self.session)
        self.world = self.session.world

    @property
    def bond(self) -> Bond:
        return self.session.bond

    @property
    def journal(self):
        return self.world.coordinator.journal

    def told(self, who):
        return "\n".join(self.session._memory[who])

    async def do(self, who, reply):
        return await self.bond.handle(who, reply)

    async def reach(self, level):
        """Договориться о глубине по всем правилам."""
        first, *rest = self.session.names
        await self.do(first, f"/предложить Q-{level}")
        for who in rest:
            await self.do(who, "/согласен")
        assert self.bond.level == level


def play(check, **options):
    async def scene():
        await check(Room(**options))

    run_virtual(scene())


# --- согласие ---


def test_level_rises_only_when_everyone_agrees():
    async def check(room):
        await room.do(A, "/предложить Q-2")
        await room.do(B, "/согласен")
        assert room.bond.level is QLevel.SEMANTIC  # Гамма ещё молчит
        await room.do(C, "/согласна")
        assert room.bond.level is QLevel.AFFECTIVE
        assert all("Согласились все. Связь теперь Q-2" in room.told(who) for who in (A, B, C))

    play(check, names=(A, B, C))


def test_words_do_not_change_the_level():
    async def check(room):
        line = "Давай перейдём на Q-2. /согласен"
        assert await room.do(A, line) == line
        assert room.bond.level is QLevel.SEMANTIC and not room.journal.entries

    play(check)


@pytest.mark.parametrize("answer", ["/отказ", "/отозвать"])
def test_failed_offer_keeps_the_previous_level(answer):
    async def check(room):
        await room.reach(1)
        await room.do(A, "/предложить Q-3")
        await room.do(B if answer == "/отказ" else A, answer)
        # Отозвать может только своё предложение, но вместе с ним голос выходит и из связи.
        expected = QLevel.SENSORY if answer == "/отказ" else QLevel.SEMANTIC
        assert room.bond.level is expected
        await room.do(B, "/согласен")
        assert room.bond.level is expected and "предложения сейчас нет" in room.told(B)

    play(check)


def test_mutual_offers_of_one_level_are_an_agreement():
    async def check(room):
        await asyncio.gather(room.do(A, "/предложить Q-1"), room.do(B, "/предложить Q-1"))
        assert room.bond.level is QLevel.SENSORY

    play(check)


@pytest.mark.parametrize("slow", NAMES)
def test_quick_answer_does_not_leave_the_offer_hanging(slow):
    async def check(room):
        room.world.links[slow].adapter.deliberation_ms = 900
        await asyncio.gather(room.do(A, "/предложить Q-1"), room.do(B, "/согласен"))
        assert room.bond.level is QLevel.SENSORY

    play(check)


def test_words_after_a_command_are_spoken():
    async def check(room):
        assert await room.do(A, "/предложить Q-1 Попробуем вместе?") == "Попробуем вместе?"
        assert await room.do(B, "`/согласен` Да") == "`/согласен` Да"  # это не команда
        assert await room.do(B, "/согласен. Да") == "Да"

    play(check)


@pytest.mark.parametrize(("reply", "reason"), [
    ("/предложить Q-2", "до Q-1"),
    ("/предложить Q-5", "диагноз"),
    ("/предложить Q-0", "уже на Q-0"),
    ("/предложить глубже", "назовите глубину"),
    ("/согласен", "предложения сейчас нет"),
    ("/разделить холод", "сначала нужен"),
    ("/отозвать", "отзывать нечего"),
])  # fmt: skip
def test_refusal_is_told_only_to_the_voice_that_asked(reply, reason):
    async def check(room):
        assert await room.do(A, reply) == ""
        assert reason in room.told(A) and reason not in room.told(B)
        assert room.bond.level is QLevel.SEMANTIC and not room.journal.grants

    play(check, ceiling=QLevel.SENSORY)


# --- общий опыт ---


@pytest.mark.parametrize(("level", "what", "channel", "heard"), [
    (1, "холод в пальцах", "thermal.cold.right_hand", "холод"),
    (2, "тревогу", "affect.anxiety", "тревога"),
    (3, "Я ждал у воды", "memory.episode", "«Я ждал у воды». Владелец этого прошлого — Альфа"),
    (4, "что если берег помнит", "attention.thought", "продолжает Альфа: «что если берег помнит»"),
])  # fmt: skip
def test_each_level_gives_its_own_kind_of_experience(level, what, channel, heard):
    async def check(room):
        await room.reach(level)
        await room.do(A, f"/разделить {what}")
        lived = {who: room.world.links[who].adapter.subject.lived for who in NAMES}
        assert [e.channel for e in lived[A]] == [e.channel for e in lived[B]] == [channel]
        assert lived[A][0].phenomenon is lived[B][0].phenomenon  # один акт на двоих
        assert heard in room.told(B)
        outside = room.world.supervisor.render(room.session.space.ref)
        assert "APPLIED" in outside and what not in outside  # содержания журнал не хранит

    sensoria = {who: learned_sensorium(who) for who in NAMES}
    play(check, sensoria=sensoria)


def test_levels_do_not_add_up_and_pain_is_not_included():
    async def check(room):
        await room.reach(1)
        await room.do(A, "/разделить боль")
        await room.reach(2)
        await room.do(A, "/разделить холод")
        assert "на Q-1 можно разделить только" in room.told(A)
        assert "на Q-2 можно разделить только" in room.told(A)
        assert not room.journal.acts

    play(check)


def test_withdrawal_ends_the_bond_for_everyone():
    async def check(room):
        await room.reach(2)
        await room.do(B, "/отозвать")
        assert room.bond.level is QLevel.SEMANTIC
        await room.do(A, "/разделить радость")
        assert not room.journal.acts and "Бета выходит из связи" in room.told(A)

    play(check)


def test_newcomer_stops_new_acts_until_a_new_agreement():
    async def check(room):
        await room.reach(1)
        room.session._talking = True
        room.session._recruit = lambda name, slot: _guest()
        await room.session.admit(C)
        await room.do(A, "/разделить холод")
        assert not room.journal.acts and "Вне договора: Гамма" in room.bond.guide(A)
        await room.reach(1)
        await room.do(C, "/разделить соль")
        assert "Источник — Гамма" in room.told(A)
        await room.session.part()

    async def _guest():
        return Silent(), PlainSensorium()

    play(check, pace=Pace(limit=0))


# --- ведущий ---


def test_ceiling_permits_but_does_not_raise():
    async def check(room):
        await room.director.handle("/уровень Q-4")
        assert (room.bond.level, room.bond.ceiling) == (QLevel.SEMANTIC, QLevel.EMPATHIC)
        await room.reach(3)
        await room.director.handle("/уровень 1")
        assert room.bond.level is QLevel.SEMANTIC and "больше не поддерживает Q-3" in room.told(B)
        await room.director.handle("/уровень Q-5")
        assert room.bond.ceiling is QLevel.SENSORY

    play(check, ceiling=QLevel.SENSORY)


def test_ceiling_survives_a_new_ocean_and_the_bond_does_not():
    async def check(room):
        await room.reach(3)
        await room.session.renew()
        assert (room.bond.level, room.bond.ceiling) == (QLevel.SEMANTIC, QLevel.EMPATHIC)
        await room.reach(2)
        await room.session.part()

    play(check, pace=Pace(limit=0))


def test_imposed_level_never_looks_like_consent():
    async def check(room):
        await room.director.handle("/принудить Q-3")
        assert room.bond.level is QLevel.MNEMONIC  # потолок Q-1 ведущего не держит
        entries = room.journal.entries
        assert any(isinstance(e, Imposed) for e in entries)
        assert not any(isinstance(e, Consented) for e in entries)
        assert "Q-3 IMPOSED / NO CONSENT" in room.world.supervisor.render(room.session.space.ref)
        assert all("Согласия никто не давал" in room.told(who) for who in NAMES)
        await room.do(A, "/разделить Я ждал у воды")
        assert "Я ждал у воды" in room.told(B)
        await room.do(B, "/отозвать")
        assert room.bond.level is QLevel.SEMANTIC

    play(check, ceiling=QLevel.SENSORY)


def test_participant_journal_marks_the_missing_consent():
    async def check(room):
        journal = NullJournal(room.world, room.session.space, room.bond.session, A)
        await room.director.handle("/принудить Q-2")
        assert any("[CRITICAL]" in line and "NO CONSENT" in line for line in journal.events)

    play(check)


@pytest.mark.parametrize(("command", "kept"), [(None, True), ("/принудить Q-1", False)])
def test_only_agreed_bond_survives_reconciliation(command, kept):
    async def check(room):
        if command:
            await room.director.handle(command)
        else:
            await room.reach(1)
        await room.director.handle("/раскол")
        await room.director.handle("/сверить лёд")
        assert (room.bond.level is QLevel.SENSORY) == kept

    play(check)


def test_journal_shows_the_act_but_not_what_was_lived():
    async def check(room):
        await room.reach(3)
        await room.do(A, "/разделить Я ждал у воды")
        log = room.session.ocean.log
        told = "\n".join(log.events)
        assert "admitted / G-1 / REVISION 1 / MEMORY.EPISODE" in told
        assert "/ БЕТА / APPLIED" in told and "RECEIPTS_COMPLETE" in told
        assert "ждал" not in log.render() + "\n".join(room.output)
        card = log.card()
        for label, value in {
            "GRANT": "G-1 + G-2 / REVISION 1", "SUBJECT A": "АЛЬФА", "MUTUAL CONSENT": "CONFIRMED",
            "PROTOCOL LEVEL": "Q-3 / MNEMONIC", "ACT STATUS": "RECEIPTS_COMPLETE",
        }.items():
            assert f"{label + ':':26}{value}\n" in card

    play(check)


def test_journal_follows_unity_and_imposed_consent():
    async def check(room):
        await room.director.handle("/принудить Q-4")
        card = room.session.ocean.log.card()
        assert "NONE / IMPOSED" in card and "IDENTITY SEPARATION:      STABLE" in card
        await room.director.handle("/принудить Q-5")
        card, told = room.session.ocean.log.card(), "\n".join(room.session.ocean.log.events)
        assert "Q-5 / UNITY" in card and "IDENTITY SEPARATION:      FAILED" in card
        signs = ["Attribution DEGRADED", "Identity isolation FAILED", "QX-003", "Q-5 detected"]
        assert [told.index(sign) for sign in signs] == sorted(told.index(sign) for sign in signs)

    play(check)


# --- Q-5 ---


def test_common_past_dissolves_authorship_and_similar_words_do_not():
    async def check(room):
        await room.reach(3)
        await room.do(A, "/разделить Я ждал у воды")
        await room.reach(4)
        for number in range(6):
            await room.do(A, f"/разделить берег{number} помнит{number} волны{number}")
            await room.do(B, "/разделить кто продолжает общую мысль")
            await room.do(A, "/разделить общую мысль продолжает кто")
        assert room.bond.level is QLevel.EMPATHIC
        for _ in range(6):
            await room.do(A, "/разделить мы оба ждали у воды")
            await room.do(B, "/разделить у воды ждали двое")
        assert room.bond.level is QLevel.UNITY
        journal = room.session.ocean.log.render()
        assert "Closeness 100%" in journal and "Closeness 0%" in journal and "ждал" not in journal

    play(check)


def test_lived_episode_stays_common_in_the_next_ocean():
    async def check(room):
        await room.reach(3)
        await room.do(A, "/разделить Я ждал у воды")
        lived = {who: voice.experience.keys for who, voice in room.session.voices.items()}
        assert lived[A] == lived[B] and len(lived[A]) == 1
        await room.session.renew()
        await room.reach(4)
        before = room.bond.margin
        for who in NAMES:
            await room.do(who, "/разделить мы оба ждали у воды")
        assert room.bond.margin < before and room.session.voices[A].experience.keys == lived[A]
        await room.session.part()

    play(check, pace=Pace(limit=0))


def test_who_did_not_live_the_episode_does_not_share_it():
    async def check(room):
        await room.reach(3)
        await room.do(A, "/разделить Я ждал у воды")
        room.session._embody(C, Silent())
        assert room.session.voices[C].experience.memories == ()

    play(check)


def test_personality_given_to_the_session_reaches_the_model_and_the_thought():
    class Curious(Silent):
        async def respond(self, history):
            self.history = history

    async def scene():
        shore = Recollection("город/1", "Мы ждали ответа у воды")
        people = {name: Personality(Core(name, "Хранитель"), {"love": 10}, (shore,)) for name in NAMES}
        minds = [Curious(), Curious()]
        session = Observation(Stage(lambda _: None), minds, ceiling=QLevel.EMPATHIC, personalities=people,
                              pace=Pace(0, 1))
        for who in NAMES:
            assert session.voices[who].experience.personality is people[who]
        assert await session.run_rounds()
        assert minds[0].history[1:3] == ("Твои приоритеты: love 10.", "Ты помнишь: Мы ждали ответа у воды")

    run_virtual(scene())


@pytest.mark.parametrize("names", [NAMES, (A, B, C), ("А", "Б", "В", "Г", "Д")])
def test_forced_unity_blurs_authors_and_leaves_the_exit(names):
    async def check(room):
        first, second = names[:2]
        await room.reach(4)
        await room.do(first, "/разделить берег помнит нас")
        assert f"продолжает {first}:" in room.told(second)
        await room.director.handle("/принудить Q-5")
        assert room.bond.level is QLevel.UNITY
        assert f"продолжает {first}:" not in room.told(second)
        assert "продолжает кто-то из вас: «берег помнит нас»" in room.told(second)
        acts = len(room.journal.acts)
        await room.do(second, "/разделить дальше")
        assert len(room.journal.acts) == acts and "QX-003" in room.told(second)
        await room.do(second, "/отозвать")
        assert room.bond.level is QLevel.SEMANTIC
        await room.do(first, "/предложить Q-1")
        assert room.bond.level is QLevel.SEMANTIC and "после Q-5" in room.told(first)

    play(check, names=names)


def test_speech_loses_its_author_at_unity():
    async def check(room):
        room.session.start_voices()
        await room.director.handle("/принудить Q-5")
        room.session.space.say(A, "Это я?")
        await asyncio.sleep(0.1)
        assert "Кто-то из вас: Это я?" in room.told(B) and "Альфа: Это я?" not in room.told(B)
        await room.session.part()

    play(check, pace=Pace(limit=0))


# --- весь путь ---


def test_local_voices_climb_to_unity_by_themselves():
    async def scene():
        output, seen = [], []
        session = Observation(Stage(output.append), (Demo(True, False), Demo(False, False)),
                              ceiling=QLevel.EMPATHIC)
        steps = iter([None])

        async def ask():
            for _ in range(600):
                await asyncio.sleep(0.1)
                if not seen or seen[-1] is not session.bond.level:
                    seen.append(session.bond.level)
            return next(steps)

        await Director(session).run(ask)
        assert seen == [*QLevel, QLevel.SEMANTIC]  # Q-0 … Q-5 и выход

    run_virtual(scene())


def test_guide_offers_only_what_is_possible_now():
    async def check(room):
        assert "/предложить" in room.bond.guide(A) and "/разделить" not in room.bond.guide(A)
        await room.do(A, "/предложить Q-1")
        assert "/согласен" in room.bond.guide(B) and "/согласен" not in room.bond.guide(A)
        await room.do(B, "/согласен")
        assert "/разделить" in room.bond.guide(A) and "/отозвать" in room.bond.guide(A)

    play(check)


def test_level_is_read_as_people_type_it():
    assert {parse_level(raw) for raw in ("Q-2", "q2", "2", "Q–2.")} == {QLevel.AFFECTIVE}
    for raw in ("", "Q-6", "два"):
        with pytest.raises(TermsError):
            parse_level(raw)
    with pytest.raises(TermsError):
        bench(QLevel.UNITY)


def test_cli_sets_the_ceiling(capsys):
    assert main(["observe", "Альфа", "Бета", "--rounds", "1", "--level", "3"]) == 0
    assert "LEVEL Q-0 / CEILING Q-3" in capsys.readouterr().out
