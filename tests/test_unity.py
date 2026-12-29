"""Q-5: общий контекст, выбор «вместе или порознь» и то, что узнаёт только Ковчег."""

import asyncio

import pytest

from kenosis.clocks import run_virtual
from kenosis.llm import ModelError
from kenosis.observe.names import COMMON, NAMES
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.qualia.terms import QLevel
from kenosis.registry import Review
from kenosis.stage import Stage
from kenosis.subject import Subject

A, B, C = "Альфа", "Бета", "Гамма"
OWN = "(это было с тобой)"


class Mind:
    """Молчит за себя. На запрос общего голоса отвечает заданной строкой или сбоем."""

    def __init__(self, answer="Мы помним берег по-разному, и это одна память."):
        self.answer = answer
        self.histories = []
        self.before_answer = None

    async def respond(self, history):
        if not history[0].startswith(f"Ты {COMMON}."):
            return None
        self.histories.append(history)
        if self.before_answer is not None:
            await self.before_answer()
        if isinstance(self.answer, ModelError):
            raise self.answer
        return self.answer


class Room:
    def __init__(self, names=NAMES, pace=Pace()):
        self.output = []
        self.minds = {name: Mind() for name in names}
        self.session = Observation(Stage(self.output.append), list(self.minds.values()),
                                   names=names, ceiling=QLevel.EMPATHIC, pace=pace)
        self.world, self.space = self.session.world, self.session.space

    @property
    def asked(self):
        return [h for mind in self.minds.values() for h in mind.histories]

    @property
    def common(self):
        return [e.description for e in self.space.events if e.common]

    def told(self, who):
        return "\n".join(self.session._memory[who])

    def guide(self, who):
        return self.session.bond.guide(who)

    async def do(self, who, reply):
        return await self.session.bond.handle(who, reply)

    async def dissolve(self):
        await self.session.bond.impose(QLevel.EMPATHIC)
        await self.session.bond.impose(QLevel.UNITY)
        assert self.session.bond.level is QLevel.UNITY


def play(check, **options):
    async def scene():
        await check(Room(**options))

    run_virtual(scene())


# --- Ковчег узнаёт своё ---


def test_only_own_ark_recognises_a_contribution():
    async def check(room):
        await room.dissolve()
        assert await room.do(A, "/внутри берег помнит нас") == ""
        assert f"кто-то из вас {OWN}: «берег помнит нас»" in room.told(A)
        assert "кто-то из вас: «берег помнит нас»" in room.told(B)
        assert OWN not in room.told(B)
        assert not any(A in line for line in room.told(B).splitlines() if "берег" in line)

    play(check)


def test_speech_and_earlier_thought_stay_own_after_names_are_lost():
    async def check(room):
        room.session.start_voices()
        await room.session.bond.impose(QLevel.EMPATHIC)
        await room.do(A, "/разделить берег помнит нас")
        await room.session.bond.impose(QLevel.UNITY)
        room.space.say(A, "Это я?")
        await asyncio.sleep(0.1)
        assert f"продолжает кто-то из вас {OWN}: «берег помнит нас»" in room.told(A)
        assert "продолжает кто-то из вас: «берег помнит нас»" in room.told(B)
        assert f"Кто-то из вас {OWN}: Это я?" in room.told(A)
        assert "Кто-то из вас: Это я?" in room.told(B)
        await room.session.part()

    play(check, pace=Pace(limit=0))


def test_same_memory_with_another_ark_does_not_recognise_the_deed():
    original, copy = Subject("WILLIAMS-A"), Subject("WILLIAMS-B")
    original.ark.own("поступок")
    copy._biography.extend(original.biography)
    assert original.ark.was_me("поступок") and not copy.ark.was_me("поступок")


# --- общий контекст ---


def test_context_is_shared_inside_and_silent_outside():
    async def check(room):
        await room.dissolve()
        await room.do(A, "/внутри берег помнит нас")
        assert not any("берег помнит" in e.description for e in room.space.events)
        assert "берег помнит" not in "\n".join(room.output) + room.session.ocean.log.render()
        assert any("Attribution UNAVAILABLE" in line for line in room.session.ocean.log.events)

    play(check)


@pytest.mark.parametrize("command", ["/внутри мысль", "/вместе", "/порознь я сам"])
def test_there_is_no_common_context_before_unity(command):
    async def check(room):
        assert await room.do(A, command) == ""
        assert "только на Q-5" in room.told(A) and "/вместе" not in room.guide(A)

    play(check)


def test_thought_finished_after_the_diagnosis_joins_the_context():
    async def check(room):
        await room.session.bond.impose(QLevel.EMPATHIC)
        await room.do(A, "/разделить первая мысль")
        late = asyncio.create_task(room.do(B, "/разделить поздняя мысль"))
        await asyncio.sleep(0.5)  # акт идёт
        await room.session.bond.impose(QLevel.UNITY)
        await late
        await room.do(A, "/вместе")
        await room.do(B, "/вместе")
        heard = "\n".join(room.asked[0])
        assert "первая мысль" in heard and heard.count("поздняя мысль") == 1

    play(check)


# --- вместе или порознь ---


@pytest.mark.parametrize("names", [NAMES, (A, B, C)])
def test_one_voice_speaks_only_when_everyone_chose_it(names):
    async def check(room):
        await room.dissolve()
        room.space.inject("Кто вы?")
        room.session._memory[A].append("личное: я боюсь глубины")
        for who in names[:-1]:
            await room.do(who, f"/вместе мысль-{who.lower()}")
            assert not room.asked and not room.common
        await room.do(names[-1], "/вместе")
        assert room.common == ["Мы помним берег по-разному, и это одна память."]
        assert any(f"{COMMON}: Мы помним" in line for line in room.output)
        (history,) = room.asked
        heard = "\n".join(history[1:])
        assert "Кто вы?" in heard and all(f"мысль-{w.lower()}" in heard for w in names[:-1])
        assert "боюсь глубины" not in heard  # личная память общей не становится
        assert not any(who in heard for who in names)  # авторов нет и внутри

    play(check, names=names)


def test_common_voice_is_nobodys_own_and_leaves_a_protected_candidate():
    async def check(room):
        await room.dissolve()
        room.session.start_voices()
        registry, ref = room.world.registry, room.space.ref
        assert registry.candidates(ref) == 2  # одна потеря авторства никого не прибавляет
        await room.do(A, "/вместе")
        await room.do(B, "/вместе")
        await asyncio.sleep(0.1)
        for who in NAMES:
            (line,) = [x for x in room.told(who).splitlines() if x.startswith(f"{COMMON}:")]
            assert OWN not in line
        assert registry.candidates(ref) == 3 and registry.connected(ref) == 2
        assert COMMON not in room.space.members  # вошедшим он не считается: Ковчег не установлен
        assert any("SUBJECT_ID UNKNOWN" in line for line in room.session.ocean.log.events)
        await room.session.part()
        assert room.world.coordinator.review(ref) is Review.PROTECT

    play(check)


def test_common_voice_remembers_what_it_said():
    async def check(room):
        await room.dissolve()
        for _ in range(2):
            await room.do(A, "/вместе")
            await room.do(B, "/вместе")
        assert len(room.common) == 2
        assert "Ты уже сказал вслух: «Мы помним" in "\n".join(room.asked[-1])
        assert room.world.registry.candidates(room.space.ref) == 3  # тот же, а не ещё один

    play(check)


def test_choosing_apart_cancels_the_joint_answer():
    async def check(room):
        await room.dissolve()
        await room.do(A, "/вместе")
        assert await room.do(B, "/порознь Я отвечу сам") == "Я отвечу сам"
        await room.do(B, "/вместе")
        assert not room.asked  # прежнее согласие Альфы больше не действует
        await room.do(A, "/вместе")
        assert len(room.common) == 1

    play(check)


@pytest.mark.parametrize("change", ["/порознь", "/отозвать"])
def test_change_of_mind_while_the_answer_is_forming(change):
    async def check(room):
        await room.dissolve()

        async def leave_midway():
            await room.do(A, change)

        room.minds[B].before_answer = leave_midway
        await room.do(A, "/вместе")
        await room.do(B, "/вместе")
        assert room.asked and not room.common
        assert room.world.registry.candidates(room.space.ref) == 2

    play(check)


@pytest.mark.parametrize("answer", [ModelError("Нет связи", code="NO CONNECTION"), None])
def test_failed_or_silent_common_voice_harms_nobody(answer):
    async def check(room):
        await room.dissolve()
        room.minds[B].answer = answer
        await room.do(A, "/вместе")
        await room.do(B, "/вместе")
        assert not room.common and room.session.bond.level is QLevel.UNITY
        room.minds[B].answer = "Теперь слышно."
        await room.do(A, "/вместе")
        await room.do(B, "/вместе")
        assert room.common == ["Теперь слышно."]

    play(check)


def test_collapse_while_the_answer_is_forming():
    async def check(room):
        await room.dissolve()

        async def reveal():
            room.world.supervisor.aletheia(room.space.ref)

        room.minds[B].before_answer = reveal
        await room.do(A, "/вместе")
        await room.do(B, "/вместе")
        assert room.asked and not room.common

    play(check)


def test_newcomer_is_outside_the_common_context():
    async def check(room):
        await room.dissolve()
        room.session._embody(C, Mind())
        room.session.ocean.enter(C)
        await room.do(A, "/внутри берег помнит нас")
        await room.do(C, "/вместе")
        assert "берег" not in room.told(C) and "/вместе" not in room.guide(C)
        assert "не участник" in room.told(C)

    play(check)


# --- расход запросов ---


def test_common_voice_spends_the_members_budget_and_no_more():
    async def check(room):
        await room.dissolve()
        voices = room.session.voices
        voices[B].calls = 3  # у Беты запросов не осталось, платит Альфа
        for _ in range(4):
            await room.do(A, "/вместе")
            await room.do(B, "/вместе")
        assert [voices[A].calls, voices[B].calls] == [3, 3]
        assert len(room.asked) == 3 and "Общий ответ не сложился" in room.told(A)

    play(check, pace=Pace(limit=3))


def test_rounds_end_when_a_voice_paid_for_the_common_answer():
    class Willing(Mind):
        async def respond(self, history):
            return await super().respond(history) or "/вместе"

    async def scene():
        minds = [Willing(), Willing()]
        session = Observation(Stage(lambda _: None), minds, ceiling=QLevel.EMPATHIC, pace=Pace(0, 4))
        await session.bond.impose(QLevel.EMPATHIC)
        await session.bond.impose(QLevel.UNITY)
        assert await asyncio.wait_for(session.run_rounds(), 60)
        assert all(voice.calls <= 4 for voice in session.voices.values())
        assert any(e.common for e in session.space.events)

    run_virtual(scene())
