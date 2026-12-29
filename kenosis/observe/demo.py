"""Голос по правилам: беседа без сети и без языковой модели."""

from __future__ import annotations

import re

from kenosis.observe.names import COMMON, ENVIRONMENT, NAMES, OUTSIDER
from kenosis.observe.ocean import RENEWED
from kenosis.qualia.terms import QLevel

# Чем делятся голоса по правилам: первый и остальные. На Q-4 они вспоминают эпизоды, прожитые вместе на Q-3:
# без общего прошлого авторство не теряется.
_SHARED = {
    QLevel.SENSORY: ("холод", "соль"),
    QLevel.AFFECTIVE: ("тревога", "радость"),
    QLevel.MNEMONIC: ("Я стоял у воды и ждал ответа", "Я нашёл на берегу чужой след"),
    QLevel.EMPATHIC: ("мы стояли у воды и ждали ответа", "и нашли на берегу чужой след"),
}


# Что голоса по правилам делают на Q-5: сначала вслух, потом внутри, потом вместе.
_UNITED = (
    ("Эту мысль продолжаю я или кто-то из вас?", "Эту мысль продолжаю я или кто-то из вас?"),
    ("/внутри вода помнит оба берега", "/внутри я помню только один берег"),
    ("/вместе спросим, чей это берег", "/вместе берег общий, следы разные"),
)


class Demo:
    """Голос по правилам: ведёт себя как участник, но ничего не понимает.

    Он показывает весь путь без сети: разговор, предмет, договоры разной глубины, Q-5 и общий ответ, а
    с ``ark`` вместо Q-5 — вскрытие Ковчега. Ответы заданы заранее и выводов о субъекте не дают.
    """

    def __init__(self, first: bool, ark: bool, who: str | None = None) -> None:
        self.first = first
        self.who = who or NAMES[int(not first)]
        self.ark = ark
        self.started = False
        self.last_event = ""
        self.last_reply = ""
        self.offered: set[int] = set()
        self.made = False
        self.shared: dict[int, int] = {}

    async def respond(self, history: tuple[str, ...]) -> str | None:
        """Выбрать следующий шаг по истории: ответить, поделиться, углубить связь или промолчать."""
        if history[0].startswith(f"Ты {COMMON}"):
            return self._join(history)
        return (self._share(history) or self._unseal(history[0]) or self._talk(history)
                or self._deepen(history[0]) or self._make())

    def _share(self, history: tuple[str, ...]) -> str | None:
        """Разделить что-то на открытой глубине, согласиться на следующую, выйти из Q-5."""
        intro = history[0]
        level = self._read(intro, "Связь сейчас")
        told = self.shared[level] = self.shared.get(level, 0) + 1
        if level == QLevel.UNITY:
            if told <= len(_UNITED):
                return _UNITED[told - 1][int(not self.first)]
            answered = any(line.startswith(f"{COMMON}: ") for line in history)
            return "/отозвать" if self.first and (answered or told > 5) else None
        # Дальше первого общего круга мыслей авторство теряется, и вскрывать Ковчег было бы некому.
        if "/разделить" in intro and told <= (1 if level < QLevel.EMPATHIC or self.ark else 6):
            return "/разделить " + _SHARED[level][int(not self.first)]
        return "/согласен" if "/согласен" in intro else None

    def _unseal(self, intro: str) -> str | None:
        """Спросить о Ковчеге. Вскрывает его первый, остальные соглашаются быть свидетелями."""
        if "/спросить" in intro or "/свидетельствовать" in intro:
            return "/спросить" if "/спросить" in intro else "/свидетельствовать"
        if not self.first:
            return None
        if "/вскрыть —" in intro:
            return "/вскрыть"
        called = re.search(r"/вскрыть ([\w-]+) —", intro)
        return called and f"/вскрыть {called[1]}"

    @staticmethod
    def _join(history: tuple[str, ...]) -> str:
        """Ответ общего голоса: последние нити рядом, без имён."""
        strands = [line.partition("«")[2].rstrip("»") for line in history if line.startswith("Одна из нитей: ")]
        return f"Во мне сразу: {'; '.join(strands[-4:])}. Это одна мысль, и она ещё не закончена."

    def _deepen(self, intro: str) -> str | None:
        """Когда говорить больше не о чем, первый предлагает следующую глубину."""
        level = self._read(intro, "Связь сейчас") + 1
        if (not self.first or "/предложить" not in intro or level in self.offered
                or level > self._read(intro, "Потолок")):
            return None
        self.offered.add(level)
        return f"/предложить Q-{level}"

    def _make(self) -> str | None:
        """Второй однажды оставляет в океане предмет."""
        if self.first or self.made:
            return None
        self.made = True
        return "/создать лодка: пустая, покачивается у самого берега"

    @staticmethod
    def _read(intro: str, label: str) -> QLevel:
        found = re.search(rf"{label}: Q-(\d)", intro)
        return QLevel(int(found[1])) if found else QLevel.SEMANTIC

    def _talk(self, history: tuple[str, ...]) -> str | None:
        for line in reversed(history[1:]):
            source, _, words = line.partition(": ")
            if source in (ENVIRONMENT, OUTSIDER):
                if line != self.last_event:
                    self.last_event = line
                    if line == f"{ENVIRONMENT}: {RENEWED}":  # в новом океане связь начинается заново
                        self.offered.clear()
                        self.shared.clear()
                    detail = words[:100]
                    if source == OUTSIDER:
                        return (f"Слышу тебя, но не вижу. «{detail}» Ты говоришь с нами?" if self.first
                                else f"Этот голос не с берега. Что ответим на «{detail}»?")
                    return (f"«{detail}» Что это для тебя значит?" if self.first
                            else f"Я тоже замечаю перемену. Можно проверить, повторится ли «{detail}»?")
                break
        if not self.started:
            self.started = True
            return "Ты слышишь меня?" if self.first else "Я здесь. Что ты видишь?"
        for line in reversed(history[1:]):
            speaker, colon, _ = line.partition(": ")
            if colon and " " not in speaker and speaker not in (self.who, ENVIRONMENT):
                if line == self.last_reply:
                    break
                self.last_reply = line
                if "Что ты видишь?" in line:
                    return "Пока только гладь воды. А ты?"
                if "Ты слышишь меня?" in line:
                    return "Да. Твой голос доносится с другого берега."
                if "А ты?" in line:
                    return "Вижу отражение. Интересно, чьё оно."
                break
        return None
