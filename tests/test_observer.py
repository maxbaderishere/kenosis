import asyncio

from kenosis.observer import Demo, NAMES, Observation
from kenosis.scenarios.stage import Stage


def test_external_event_during_parallel_dialogue():
    async def check():
        release = asyncio.Event()

        class Voice:
            def __init__(self):
                self.started = asyncio.Event()
                self.heard = asyncio.Event()
                self.history = []

            async def respond(self, history):
                self.history.append(history)
                self.started.set()
                await release.wait()
                if "Среда: Снег" in history:
                    self.heard.set()
                    return "Вижу снег"
                return "Привет"

        a, b = Voice(), Voice()
        output = []
        session = Observation(Stage(output.append), (a, b), interval=0, limit=3)
        steps = iter(["Снег", "/журнал", "/выход"])

        async def ask():
            step = next(steps)
            assert session.space.members == frozenset(NAMES)
            if step == "Снег":
                await asyncio.gather(a.started.wait(), b.started.wait())
            else:
                release.set()
                await asyncio.gather(a.heard.wait(), b.heard.wait())
            return step

        await asyncio.wait_for(session.run(ask), 2)
        assert not session.space.members
        assert "Альфа входит" in a.history[0] and "Альфа входит" not in b.history[0]
        assert {e.actor for e in session.space.events if e.description == "Вижу снег"} == set(NAMES)
        assert any("3. Среда: Снег" in line for line in output)

    asyncio.run(check())


def test_ark_is_unrepresentable_for_both():
    async def check():
        session = Observation(Stage(lambda _: None), (Demo(True, True), Demo(False, True)),
                              ark=True, interval=0, limit=2)

        async def ask():
            while len(session.space.events) < 7:
                await asyncio.sleep(0)
            return None

        await asyncio.wait_for(session.run(ask), 2)
        assert {e.actor for e in session.space.events if "непредставимое" in e.description} == set(NAMES)

    asyncio.run(check())
