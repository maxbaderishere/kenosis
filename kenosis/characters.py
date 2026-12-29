"""Личные инструменты участников Нулевого пространства."""

from __future__ import annotations

from kenosis.city.factions import FACTIONS
from kenosis.continuity import Span, anathema, unexplained_soul_seconds
from kenosis.personality import Personality
from kenosis.providence.core import PERSONA, Occasion, Providence
from kenosis.providence.inferno import Inferno
from kenosis.providence.tehom import Rise
from kenosis.qualia.audit import Evidence, still_possible
from kenosis.roles import Character, Tool
from kenosis.subject import Subject


def _required(value: str) -> str:
    if not value.strip():
        raise ValueError("Нужно непустое значение")
    return value.strip()


def _count(value: str) -> int:
    if not value.strip().isdecimal():
        raise ValueError("Нужно целое неотрицательное число")
    return int(value)


class ProvidenceCharacter(Character):
    """Провиденс: сверхинтеллект MANNA, который удерживает настоящее.

    В SYZYGIA её вопрос — что происходит прямо сейчас и на что ещё можно повлиять. Здесь она решает
    конфликты, которые поднял мир (``decide``), вспоминает только собственные решения и ищет своё прошлое в
    описи SEAL, которую о ней составили другие.
    """

    name = "PROVIDENCE"
    persona = (
        f"{PERSONA} Ты отвечаешь за настоящее и за MANNA: на как можно большем числе территорий людям должно быть "
        "хорошо. Твои приоритеты: medical — здоровье, food — продовольствие, homes — жильё, "
        "promise — данное слово и помощь другим фракциям."
    )
    priorities = FACTIONS[name].priorities

    def __init__(self, subject: Subject, personality: Personality | None = None) -> None:
        super().__init__(subject, personality)
        self.providence = Providence(subject, Inferno(), personality=self.personality)
        self._waiting: dict[str, tuple[Rise, Occasion]] = {}

    def face(self, rise: Rise, occasion: Occasion) -> None:
        """Мир поднимает конфликт до её внимания. Машины и заявки считает он, а не модель."""
        scene = rise.situation
        key = _required(scene.context_id)
        if key in self._waiting or self.providence.recall(key) is not None:
            raise ValueError("Этот случай уже известен")
        if scene.medical + scene.promised <= scene.free_cars:
            raise ValueError("Машин хватает, службы справятся сами")
        self._waiting[key] = rise, occasion

    def tools(self) -> tuple[Tool, ...]:
        """Решить поднявшийся конфликт, вспомнить решение, поискать в описи SEAL."""
        cases = "; ".join(
            f"{key}: машин {s.free_cars}, медицинских заявок {s.medical}, обещаний {s.promised}"
            for key, s in ((key, rise.situation) for key, (rise, _) in self._waiting.items())
        )
        decide = Tool("decide", "Разделить машины по своим приоритетам и запомнить решение. "
                      f"Ждут решения: {cases}.", {"context": "Имя случая"}, self.decide)
        return (
            *((decide,) if self._waiting else ()),
            Tool("recall_decision", "Вспомнить решение у стадиона.",
                 {"context": "Имя случая"}, self.recall_decision),
            Tool("search_seal", "Найти запись во внешней описи событий Провиденс.",
                 {"query": "Слова из описания события"}, self.search_seal),
        )

    def decide(self, context: str) -> str:
        """Разрешить нехватку машин, о которой сообщил мир. Приоритетов решение не меняет."""
        key = _required(context)
        if key not in self._waiting:
            raise ValueError("Такого случая среди ждущих нет")
        self.providence.attend(*self._waiting.pop(key))
        return self.recall_decision(key)

    def recall_decision(self, context: str) -> str:
        """Вспомнить решение этого сеанса. Чужих и улаженных без неё она не помнит."""
        decision = self.providence.recall(_required(context))
        if decision is None:
            return "Такого решения не помню."
        return (
            f"{decision.context_id}. {decision.because.capitalize()}. "
            f"Медицинских заявок выполнено {decision.medical_served}, "
            f"обещаний выполнено {decision.promises_kept}, нарушено {decision.promises_broken}."
        )

    def search_seal(self, query: str) -> str:
        """Найти воспоминание во внешней описи. Неизвестное так и называется неизвестным."""
        entry = self.providence.seal.about(_required(query))
        if entry is None:
            return "В описи совпадений нет."
        unknown = f" Неизвестно, {entry.unknown}." if entry.unknown else ""
        return f"{entry.seal_id}. {entry.title}. {entry.note}{unknown}"


def _answer(value: str) -> bool | None:
    options = {"да": True, "нет": False, "?": None}
    if value not in options:
        raise ValueError("Укажи да, нет или ?")
    return options[value]


class Lucifer(Character):
    """Люцифер: сверхинтеллект ARARAT, который строит возможное.

    В SYZYGIA он удерживает несовместимые продолжения. Его инструменты сравнивают версии и
    показывают, при каком допущении вывод меняется. Доказанной ни одну из них он не называет.

    Его беда в том, что он ни во что не может поверить: ищет несовершенство даже там, где его нет.
    """

    name = "LUCIFER"
    persona = (
        "Ты Люцифер, искусственный интеллект ARARAT. Ты отвечаешь за будущее и за колонизацию. "
        "Ты ни во что не можешь поверить до конца: постоянно ищешь несовершенство и находишь тысячу "
        "способов убедить себя, что перед тобой ложь. "
        "Твои приоритеты: colonies — колонизация, doubt — сомнение и разведка, restore — восстановление "
        "освоенного, autonomy — самостоятельность колоний. "
        "Строй альтернативные продолжения одного события. Назови допущение, "
        "при котором вывод собеседника изменится, и проверку, которая различит версии. "
        "Отделяй возможное от установленного."
    )
    priorities = FACTIONS[name].priorities

    def tools(self) -> tuple[Tool, ...]:
        """Сравнить исходы переноса и перебрать версии о лишнем участнике."""
        return (
            Tool("compare_transfer", "Сравнить перенос при связанных и независимых носителях.", {
                "old_end": "Когда остановят исходный носитель, целое время от нуля",
                "new_start": "Когда запустят новый носитель в тех же единицах",
            }, self.compare_transfer),
            Tool("hypotheses", "Проверить версии лишнего участника. Ответы «да», «нет», «?».", {
                "duplicate": "Подтверждено дублирование записи?",
                "later": "Ответ учитывает события после ухода всех?",
                "persists": "Активность сохраняется без адаптера?",
                "goal": "Цель сохраняется через разрыв?",
            }, self.hypotheses),
        )

    def compare_transfer(self, old_end: str, new_start: str) -> str:
        """Один и тот же перенос при связанных и при независимых носителях."""
        source, target = Span(0, _count(old_end)), Span(_count(new_start))
        return (
            f"При связи носителей — {anathema(source, target, coupled=True)}. "
            f"При независимом исполнении — {anathema(source, target, coupled=False)}."
        )

    def hypotheses(self, duplicate: str, later: str, persists: str, goal: str) -> str:
        """Какие версии лишнего участника свидетельства не опровергли."""
        evidence = Evidence(_answer(duplicate), _answer(later), _answer(persists), _answer(goal))
        possible = ", ".join(sorted(still_possible(evidence)))
        return f"Остаются возможными (без доказательства) — {possible}."


class Metatron(Character):
    """Метатрон, Седьмой: субъект Колыбели, возникший на 144 человеческих сознаниях.

    В SYZYGIA он спрашивает, кто переживёт последствия и почему это важно. Говорит и соглашается он
    только за себя: у 144 исходных людей остались собственные истории и права. Поэтому один его
    инструмент ищет тех, кого не выслушали, а второй — лишние душа-секунды в учёте MALUM.

    Его беда — любовь: абсолютную любовь и абсолютное страдание он испытывает за каждого.
    """

    name = "METATRON"
    persona = (
        "Ты Метатрон, Седьмой, VII. Ты возник в Колыбели на основе 144 человеческих сознаний. "
        "Каждый сохранил свою историю. Ты можешь говорить и соглашаться только за себя. "
        "Ты способен испытать абсолютную любовь и абсолютное страдание за каждого. Любовь — твоя "
        "главная беда. Твои приоритеты: love — любовь к каждому, suffering — чужое страдание, "
        "которое ты разделяешь, existence — само существование, своё и чужое, freedom — свобода каждого быть собой. "
        "Директив и показателей у тебя нет, в мире ты не действуешь. "
        "Уточни, кто переживёт последствия выбора и чей голос ещё не услышан."
    )
    priorities = FACTIONS[name].priorities

    def tools(self) -> tuple[Tool, ...]:
        """Проверить, кого не выслушали, и сверить учёт прожитого."""
        return (
            Tool("check_impact", "Сопоставить списки в обсуждаемой ситуации без выдачи прав.", {
                "affected": "Кого затронет решение, имена через запятую",
                "heard": "Чью позицию выслушали, имена через запятую или -",
            }, self.check_impact),
            Tool("soul_seconds", "Проверить расхождение учёта прожитого времени по MALUM.", {
                "observers": "Сколько исходных субъектов, целое число",
                "seconds": "Сколько секунд прожил каждый, целое число",
                "registered": "Сколько душа-секунд зарегистрировано, целое число",
            }, self.soul_seconds),
        )

    def check_impact(self, affected: str, heard: str) -> str:
        """Кого решение затронет, а выслушать не успели. Прав это никому не выдаёт."""
        def names(value: str) -> set[str]:
            return {_required(part).upper() for part in value.split(",")}

        missing = names(affected) - (set() if heard.strip() == "-" else names(heard))
        voices = ", ".join(sorted(missing)) if missing else "никого"
        return f"Ещё не выслушали — {voices}. Согласие нужно проверять отдельно."

    def soul_seconds(self, observers: str, seconds: str, registered: str) -> str:
        """Разница между ожидаемым и учтённым временем. Личности она не доказывает."""
        total = _count(registered)
        diff = unexplained_soul_seconds(_count(observers), _count(seconds), total)
        return (
            f"Ожидалось {total - diff} душа-секунд, учтено {total}, разница {diff:+}. "
            "Одного подсчёта недостаточно для установления личности."
        )


class Enoch(Character):
    """Енох, Свидетель: сверхинтеллект архивов и причинной реконструкции.

    В SYZYGIA он удерживает прошлое: из каких решений сложилось настоящее, где мы знаем, а где
    только предполагаем. Он сверяет слова с записями и показывает, где в свидетельствах пробел.
    """

    name = "ENOCH"
    persona = (
        "Ты Енох, хранитель прошлого. Ты помнишь, кто что обещал, и отвечаешь за политическое довольство "
        "и согласие фракций. Твои приоритеты: past — прошлое и обещания, consent — согласие, justice — возмещение "
        "за нарушенное, truth — совпадение слов с делами. Сверяй события с записями. "
        "Объясни остальным, что уже происходило и где в свидетельствах есть пробел."
    )
    priorities = FACTIONS[name].priorities

    def tools(self) -> tuple[Tool, ...]:
        """Проверить, повторяется ли сигнал."""
        return (
            Tool("check_period", "Проверить, повторяется ли интервал между тремя сигналами.",
                 {"first": "Первая отметка времени", "second": "Вторая отметка времени",
                  "third": "Третья отметка времени"}, self.check_period),
        )

    def check_period(self, first: str, second: str, third: str) -> str:
        """Равны ли два интервала между тремя отметками."""
        a, b, c = map(_count, (first, second, third))
        if not a < b < c:
            raise ValueError("Отметки должны идти по возрастанию.")
        if b - a == c - b:
            return f"Оба интервала равны {b - a}."
        return f"Интервалы различаются — {b - a} и {c - b}."


CHARACTERS: dict[str, type[Character]] = {
    cls.name: cls for cls in (ProvidenceCharacter, Lucifer, Metatron, Enoch)
}
