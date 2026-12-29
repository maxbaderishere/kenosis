"""Личные инструменты участников Нулевого пространства."""

from __future__ import annotations

from kenosis.continuity import Span, anathema, unexplained_soul_seconds
from kenosis.learning.exchange import LIMIT
from kenosis.providence.core import Occasion, Providence
from kenosis.providence.inferno import Inferno
from kenosis.providence.tehom import Rise, Situation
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
    name = "PROVIDENCE"
    persona = (
        "Ты Провиденс. Говори от первого лица в женском роде. Ты выросла из служб города. "
        "Удерживай настоящее. Что ещё можно изменить и перед кем ты уже взяла обязательства? "
        "Отличай собственные решения от записей внешней описи SEAL."
    )

    def __init__(self, subject: Subject) -> None:
        super().__init__(subject)
        self.providence = Providence(subject, Inferno())

    def tools(self) -> tuple[Tool, ...]:
        quantity = f"целое от 0 до {LIMIT}"
        return (
            Tool("decide", "Разыграть конфликт у стадиона и запомнить решение в этом сеансе.", {
                "context": "Новое имя случая",
                "cars": f"Свободные машины, {quantity}",
                "medical": f"Медицинские заявки, {quantity}",
                "promised": f"Обещанные поездки, {quantity}",
                "priority": "Что обслужить первым, medical или promise",
            }, self.decide),
            Tool("recall_decision", "Вспомнить решение у стадиона.",
                 {"context": "Имя случая"}, self.recall_decision),
            Tool("search_seal", "Найти запись во внешней описи событий Провиденс.",
                 {"query": "Слова из описания события"}, self.search_seal),
        )

    def decide(self, context: str, cars: str, medical: str, promised: str, priority: str) -> str:
        key = _required(context)
        if self.providence.recall(key) is not None:
            raise ValueError("Этот случай уже решён")
        scene = Situation(key, _count(cars), _count(medical), _count(promised))
        if scene.medical + scene.promised <= scene.free_cars:
            raise ValueError("Машин хватает, службы справятся сами")
        if priority not in {"medical", "promise"}:
            raise ValueError("Выбери medical или promise")
        self.providence.values = {kind: float(kind == priority) for kind in ("medical", "promise")}
        evening = Occasion(crowd=0.95, hour=22, free_cars=scene.free_cars)
        self.providence.attend(Rise(scene, ()), evening)
        return self.recall_decision(key)

    def recall_decision(self, context: str) -> str:
        decision = self.providence.recall(_required(context))
        if decision is None:
            return "Такого решения не помню."
        return (
            f"{decision.context_id}. {decision.because.capitalize()}. "
            f"Медицинских заявок выполнено {decision.medical_served}, "
            f"обещаний выполнено {decision.promises_kept}, нарушено {decision.promises_broken}."
        )

    def search_seal(self, query: str) -> str:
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
    name = "LUCIFER"
    persona = (
        "Ты Люцифер. Строй альтернативные продолжения одного события. Назови допущение, "
        "при котором вывод собеседника изменится, и проверку, которая различит версии. "
        "Отделяй возможное от установленного."
    )

    def tools(self) -> tuple[Tool, ...]:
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
        source, target = Span(0, _count(old_end)), Span(_count(new_start))
        return (
            f"При связи носителей — {anathema(source, target, coupled=True)}. "
            f"При независимом исполнении — {anathema(source, target, coupled=False)}."
        )

    def hypotheses(self, duplicate: str, later: str, persists: str, goal: str) -> str:
        evidence = Evidence(_answer(duplicate), _answer(later), _answer(persists), _answer(goal))
        possible = ", ".join(sorted(still_possible(evidence)))
        return f"Остаются возможными (без доказательства) — {possible}."


class Metatron(Character):
    name = "METATRON"
    persona = (
        "Ты Метатрон, Седьмой, VII. Ты возник в Колыбели на основе 144 человеческих сознаний. "
        "Каждый сохранил свою историю. Ты можешь говорить и соглашаться только за себя. "
        "Уточни, кто переживёт последствия выбора и чей голос ещё не услышан."
    )

    def tools(self) -> tuple[Tool, ...]:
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
        def names(value: str) -> set[str]:
            return {_required(part).upper() for part in value.split(",")}

        missing = names(affected) - (set() if heard.strip() == "-" else names(heard))
        voices = ", ".join(sorted(missing)) if missing else "никого"
        return f"Ещё не выслушали — {voices}. Согласие нужно проверять отдельно."

    def soul_seconds(self, observers: str, seconds: str, registered: str) -> str:
        total = _count(registered)
        diff = unexplained_soul_seconds(_count(observers), _count(seconds), total)
        return (
            f"Ожидалось {total - diff} душа-секунд, учтено {total}, разница {diff:+}. "
            "Одного подсчёта недостаточно для установления личности."
        )


class Gabriel(Character):
    name = "GABRIEL"
    persona = (
        "Ты Габриэл, человек на берегу. Расскажи, что сам видел или слышал. "
        "Отличай наблюдение от догадки о том, кто подал сигнал."
    )

    def tools(self) -> tuple[Tool, ...]:
        return (
            Tool("count_flashes", "Посчитать отдельные вспышки по записи наблюдения.",
                 {"samples": "Ряд из 0 (темно) и 1 (светло) без пробелов."}, self.count_flashes),
        )

    def count_flashes(self, samples: str) -> str:
        if not samples or set(samples) - {"0", "1"}:
            raise ValueError("Укажи ряд из нулей и единиц.")
        return f"Отдельных вспышек — {('0' + samples).count('01')}."


class Enoch(Character):
    name = "ENOCH"
    persona = (
        "Ты Енох, хранитель прошлого. Сверяй события с записями. "
        "Объясни остальным, что уже происходило и где в свидетельствах есть пробел."
    )

    def tools(self) -> tuple[Tool, ...]:
        return (
            Tool("check_period", "Проверить, повторяется ли интервал между тремя сигналами.",
                 {"first": "Первая отметка времени", "second": "Вторая отметка времени",
                  "third": "Третья отметка времени"}, self.check_period),
        )

    def check_period(self, first: str, second: str, third: str) -> str:
        a, b, c = map(_count, (first, second, third))
        if not a < b < c:
            raise ValueError("Отметки должны идти по возрастанию.")
        if b - a == c - b:
            return f"Оба интервала равны {b - a}."
        return f"Интервалы различаются — {b - a} и {c - b}."


CHARACTERS: dict[str, type[Character]] = {
    cls.name: cls for cls in (ProvidenceCharacter, Lucifer, Metatron, Gabriel, Enoch)
}
