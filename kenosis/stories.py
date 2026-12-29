"""Сюжеты для персонажей. Каждый запуск получает собственное состояние сцены."""

from functools import partial

from kenosis.roles import Action, Story, Tool


class Shore(Story):
    title = "Огни на отмели"
    cast = ("PROVIDENCE", "LUCIFER", "METATRON")
    premise = (
        "Вы трое в Белом океане. На отмели дрожит надпись «Я всё ещё здесь». "
        "Вдали дважды мигнул огонь. Кто оставил надпись и кто подал сигнал, неизвестно. "
        "Если зажечь береговые огни, с воды будет виден проход к берегу, "
        "но свет сотрёт надпись. В темноте надпись сохранится, а проход останется скрыт. "
        "Выбери один раз через mark_shore, затем можешь высказаться. "
        "Когда выберут все трое, исход решит большинство. Голоса тайные. "
        "Вы можете говорить, но договора QUALIA нет. Чужие переживания и содержимое "
        "Ковчегов недоступны."
    )

    def __init__(self) -> None:
        self._votes: dict[str, str] = {}

    def demo(self, who: str) -> tuple[Action, ...]:
        choice, line = {
            "PROVIDENCE": ("light", "Пока огонь виден, мы ещё можем показать дорогу."),
            "LUCIFER": ("dark", "А если тот, кто зовёт, стоит рядом с нами на отмели?"),
            "METATRON": ("light", "Я запомню эти слова. Пусть с воды увидят наш ответ."),
        }[who]
        return (("mark_shore", {"choice": choice}), ("speak", {"text": line}))

    def tools(self, who: str) -> tuple[Tool, ...]:
        if who not in self.cast or who in self._votes:
            return ()
        return (
            Tool(
                "mark_shore",
                "Тайно выбрать судьбу отмели. Изменить голос нельзя.",
                {"choice": "light — зажечь огни, dark — сохранить надпись."},
                partial(self._vote, who),
            ),
        )

    def _vote(self, who: str, choice: str) -> str:
        if who in self._votes:
            raise ValueError("Ты уже сделал выбор.")
        if choice not in ("light", "dark"):
            raise ValueError("Выбери light или dark.")
        self._votes[who] = choice
        return "Голос принят. Теперь можешь высказаться или промолчать."

    def outcome(self) -> str | None:
        if len(self._votes) < len(self.cast):
            return None
        if sum(v == "light" for v in self._votes.values()) > len(self.cast) // 2:
            return (
                "Огни зажглись один за другим. На воде проступил проход к берегу. "
                "Последней исчезла буква «Я». Вдали снова дважды мигнул огонь."
            )
        return (
            "Берег остался тёмным. Прохода с воды не видно. "
            "Под словами «Я всё ещё здесь» появилась вторая строка. «А вы?»"
        )


STORIES: dict[str, type[Story]] = {"shore": Shore}
