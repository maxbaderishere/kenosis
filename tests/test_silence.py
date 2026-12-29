"""Молчание: пока ничего не случилось, голос модель не спрашивает."""

import asyncio

import pytest

from kenosis.clocks import run_virtual
from kenosis.monitor import VoiceState
from kenosis.observe.casting import PACES, Voices
from kenosis.observe.demo import Demo
from kenosis.observe.director import Director
from kenosis.observe.pace import Pace
from kenosis.observe.session import Observation
from kenosis.qualia.terms import QLevel
from kenosis.stage import Stage


class Lines:
    """Говорит заданное, затем молчит. Помнит, что и когда у него спросили."""

    def __init__(self, *lines):
        self.lines = iter(lines)
        self.asked = []

    async def respond(self, history):
        self.asked.append((asyncio.get_running_loop().time(), history))
        return next(self.lines, None)


class Watched(Demo):
    async def respond(self, history):
        self.__dict__.setdefault("asked", []).append((asyncio.get_running_loop().time(), history))
        return await super().respond(history)


def directed(voices, *lines, pace=Pace(), every=300, **options):
    """Вводить по строке раз в ``every`` секунд. Вернуть число запросов каждого голоса перед вводом."""
    counts = []

    async def scene():
        session = Observation(Stage(lambda _: None), voices, pace=pace, **options)
        script = iter(lines)

        async def ask():
            await asyncio.sleep(every)
            counts.append([len(voice.asked) for voice in voices])
            return next(script, None)

        await Director(session).run(ask)
        return session

    return run_virtual(scene()), counts


def in_rounds(*voices, limit):
    async def scene():
        session = Observation(Stage(lambda _: None), voices, pace=Pace(0, limit))
        assert await session.run_rounds()
        return session

    return run_virtual(scene())


@pytest.mark.parametrize("mode", [Voices.LOCAL, Voices.LIVE])
def test_silent_voice_asks_once_until_something_happens(mode):
    voices = Lines(), Lines()
    _, counts = directed(voices, "/событие Снег", "Вы здесь?", pace=PACES[mode])
    assert counts == [[1, 1], [2, 2], [3, 3]]
    for voice in voices:
        moment, history = voice.asked[1]
        assert moment == pytest.approx(300, abs=0.1) and "Среда: Снег" in history


def test_reply_of_another_voice_wakes_a_silent_one():
    speaker, listener = Lines(None, "Ты ещё здесь?"), Lines()
    directed((speaker, listener), "Снег")
    assert [len(speaker.asked), len(listener.asked)] == [3, 3]  # начало, снег, реплика
    assert "Альфа: Ты ещё здесь?" in listener.asked[-1][1]


def test_new_ceiling_wakes_silent_voices():
    """Потолок виден во вводной. Без события ждущий голос о нём не узнал бы."""
    voices = Lines(), Lines()
    _, counts = directed(voices, "/уровень Q-3", "/уровень Q-3")
    assert counts == [[1, 1], [2, 2], [2, 2]]
    assert "Потолок: Q-3" in voices[0].asked[1][1][0]


def test_silent_voice_is_asked_again_in_a_new_ocean():
    voices = Lines(), Lines()
    _, counts = directed(voices, "/раскрытие", "/новый")
    assert counts == [[1, 1], [1, 1], [2, 2]]


def test_rounds_pass_a_silent_voice_until_there_is_news():
    speaker, listener = Lines(None, "Слышишь?"), Lines()
    in_rounds(speaker, listener, limit=5)
    assert [len(speaker.asked), len(listener.asked)] == [1, 1]  # молчат оба: говорить уже не о чем

    speaker, listener = Lines("Раз", "Два"), Lines()
    session = in_rounds(speaker, listener, limit=5)
    assert [len(speaker.asked), len(listener.asked)] == [3, 3]
    assert "Альфа: Два" in listener.asked[-1][1]
    assert {m.state for m in session.reading().members} == {VoiceState.STOPPED}


def test_last_words_in_rounds_are_answered():
    """Говоривший ушёл, но остальные ещё слышат его прощание."""
    leaving, listener = Lines("Раз", "/уйти Прощайте"), Lines()
    in_rounds(leaving, listener, limit=5)
    assert "Альфа: Прощайте" in listener.asked[-1][1]


@pytest.mark.parametrize("ark", [False, True])
def test_local_voices_never_repeat_a_request(ark):
    voices = Watched(True, ark), Watched(False, ark)
    directed(voices, "Снег", ceiling=QLevel.EMPATHIC, ark=ark)
    for voice in voices:
        histories = [history for _, history in voice.asked]
        assert all(a != b for a, b in zip(histories, histories[1:]))
