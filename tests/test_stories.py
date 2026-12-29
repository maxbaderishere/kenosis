"""Сценарии и консоль целиком."""

import asyncio

import pytest

from kenosis.clocks import run_virtual
from fixtures.console import converse
from fixtures.scenarios import SCENARIOS
from kenosis.stage import Stage

FACTS = {
    "ocean": ["Переживаний у Провиденс: 0", "у каждого своё", "душа-секунд 7.0"],
    "dialects": ["Договор закрыт: калибровка", "Договор открыт"],
    "receipt": ["договор закрыт: отзыв", "шкала времени договора утрачена", "испытала холод: 1"],
    "twins": ["Совпадают полностью: True", "в первом мире True, во втором False"],
    "spaces": ["Океан: звонит", "опаздывает", "ещё нужен: HOME#1"],
    "group": ["GABRIEL пережил только: thermal.cold.right_hand.", "согласие дано на другой договор"],
    "lust": ["LUST: чувство возвращается к METATRON", "круг затухает"],
    "syzygia": ["Мысль погасла", "QX-003", "решение: PROTECT", "Реестр отстал на поколение: HOLD"],
    "contact": [
        "HUMAN → PROVIDENCE: договор закрыт, калибровка",
        "HUMAN → PROVIDENCE: thermal.cold.right_hand",
        "PROVIDENCE → HUMAN: auditory.surf",
        "LLM: семантическая связь с FLN-04/OCEAN#12 не возникла",
        "В сцене по-прежнему: HUMAN, PROVIDENCE.",
    ],
    "forms": [
        "Историй в реестре: 147", "сеть взаимозависимых носителей",
        "вычислительный кластер: семантическая связь с FLN-04/OCEAN#12 не возникла",
        "№ 039 принял приглашение", "№ 040 отказался от встречи. Обнулить его контекст можно: False",
        "PROVIDENCE пережил: thermal.cold.right_hand, сила 0.", "PROVIDENCE: auditory.surf",
        "сборка не поддерживает такую глубину", "LΩ: в Нулевом пространстве не представима",
        "GABRIEL → RAKIA: мозг, порядок 1: вход исключён", "Остались: 039, METATRON, PROVIDENCE",
    ],
    "fleet": ["С каналом"],
    "cogito": ["All of them."],
    "stadium": ["Нарушено обещаний: 1", "до внимания дошло: 0", "Помнит ли она ливень: False"],
    "vigil": ["Можно ли обнулить контекст: False"],
    "inferno": [
        "WHITEOUT           REFER LIMBO", "QLP-001173         HOLD LIMBO DOGMA HARM",
        "QUALIA             HOLD LUST", "HOME-75            FROZEN HARM FRAUD OATH",
        "HOME-75 / SPEECH   PASS",
    ],
    "whiteout": ["REFER LIMBO", "SEAL-004", "120 с", "погрешность: неизвестна"],
    "stars": ["DENIED"],
    "veil": [
        "Ответ Завесы: непредставимое", "TEST-B в том же океане продолжается: RECEIPTS_COMPLETE",
        "Акт B-2: IN_DOUBT", "доступ CLOSED, снаружи видно UNKNOWN, остаток HOLD",
        "Ковчега Люцифера с FLN-04/OCEAN#12: нет", "Ковчега Люцифера с FLN-04/OCEAN#13: держится",
        "HOME#1: доступ OPEN, снаружи видно INTACT", "уточнили старый акт: RECEIPTS_COMPLETE",
        "FLN-04/OCEAN#13: договор привязан к другому экземпляру среды",
        "SIMULATOR ONLY / ALETHEIA / APOCALYPSIS",
    ],
}  # fmt: skip


def test_every_scenario_has_checked_facts():
    assert FACTS.keys() == SCENARIOS.keys()


@pytest.mark.parametrize("name", SCENARIOS)
def test_scenario(name):
    lines: list[str] = []
    SCENARIOS[name].run(Stage(lines.append))
    told = "\n".join(lines)
    for fact in FACTS[name]:
        assert fact in told


def test_console_is_not_turn_based():
    lines: list[str] = []
    script = iter([
        (0, "коснуться"), (10, "разделить боль"), (3, "разделить холод"), (2, "отозвать"),
        (3, "расскажи про китов"), (2, "помнит"), (0, "журнал"), (30, "уйти"),
    ])  # fmt: skip

    async def ask() -> str | None:
        pause, line = next(script)
        await asyncio.sleep(pause)
        return line

    run_virtual(converse(ask, Stage(lines.append)))
    told = "\n".join(lines)
    assert "Я вижу круги" in told
    assert "Договора нет: отказ" in told
    assert "Это холод" in told
    assert "Рассказы о китах" in told
    assert "Я вспомнила" in told  # заговорила сама, пока Габриэл молчал
    assert "Вы вышли. Пространство: PROTECT" in told  # Провиденс осталась на берегу
