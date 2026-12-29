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


class Council(Story):
    title = "Пятый сигнал"
    cast = ("GABRIEL", "ENOCH", "LUCIFER", "PROVIDENCE", "METATRON")
    premise = (
        "В Белом океане гаснет маяк. Из тумана зовут на помощь. У каждого один импульс. "
        "Чтобы установить связь, нужно и послать позывной, и услышать ответ. "
        "Габриэл видел позывной, Енох знает длительность ответа. "
        "Сначала направь свой импульс через route_pulse, затем одной фразой сообщи "
        "остальным свой выбор и подсказку, если она у тебя есть. "
        "Само действие видишь только ты. После пятого решения маяк включится один раз."
    )
    _clues = {
        "GABRIEL": "Ты видел 0110010. На каждую отдельную вспышку позывного нужен импульс передачи.",
        "ENOCH": "В архиве ответ звучал на отметках 2, 5 и 8. Приём нужен на весь один интервал, "
                 "по импульсу за единицу времени.",
    }

    def __init__(self) -> None:
        self._routes: dict[str, str] = {}

    def demo(self, who: str) -> tuple[Action, ...]:
        mode, line = {
            "GABRIEL": ("send", "Я видел две вспышки. Даю первую, нужна ещё одна."),
            "ENOCH": ("listen", "По архиву ответ занимает три такта. Один я уже слушаю."),
            "LUCIFER": ("send", "Добавляю вторую вспышку. Теперь проверим, ответят ли нам."),
            "PROVIDENCE": ("listen", "Беру второй такт приёма. Седьмой, за тобой третий."),
            "METATRON": ("listen", "Слушаю третий. Дадим им договорить."),
        }[who]
        return (("route_pulse", {"mode": mode}), ("speak", {"text": line}))

    def tools(self, who: str) -> tuple[Tool, ...]:
        if who not in self.cast or who in self._routes:
            return ()
        return (
            Tool("route_pulse", "Направить единственный импульс. " + self._clues.get(who, ""),
                 {"mode": "send — передать, listen — слушать."}, partial(self._route, who)),
        )

    def _route(self, who: str, mode: str) -> str:
        if who in self._routes:
            raise ValueError("Импульс уже направлен.")
        if mode not in ("send", "listen"):
            raise ValueError("Выбери send или listen.")
        self._routes[who] = mode
        return "Импульс направлен. Можешь передать слово следующему."

    def outcome(self) -> str | None:
        if len(self._routes) < len(self.cast):
            return None
        sent = sum(mode == "send" for mode in self._routes.values())
        if sent < 2:
            return "Маяк не смог дать две вспышки позывного. Из тумана снова зовут на помощь."
        if sent > 2:
            return "Позывной ушёл, но на три такта приёма не хватило энергии. Ответ потерян."
        return "Две вспышки. За три такта приёма вы слышите весь ответ. «Вижу вас. Иду на свет»."


STORIES: dict[str, type[Story]] = {"shore": Shore, "council": Council}
