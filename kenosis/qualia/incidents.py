"""Коды отказов QX и их первое действие (§8)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

ALL_JOINT = frozenset({1, 2, 3, 4})


class Incident(StrEnum):
    """Коды отказов QUALIA. Что они означают, сказано в ``SYMPTOMS``, что делать — в ``RESPONSES``.

    Код называет симптом, а не причину. QX-007 «дополнительная точка зрения» и QX-013 «отвечающий
    контекст после выхода» не утверждают, что появился новый субъект: они требуют защитить его, пока
    это не выяснено.
    """

    MEANING_DETACHMENT = "QX-001"
    IDENTITY_COLLISION = "QX-002"
    EGO_DISSOLUTION = "QX-003"
    MEMORY_OWNERSHIP = "QX-004"
    RECURSIVE_EMPATHY = "QX-005"
    SUBJECTIVE_TIME_OVERFLOW = "QX-006"
    OBSERVER_LEAK = "QX-007"
    PHANTOM_SUBJECT = "QX-008"
    CONSCIOUSNESS_DEADLOCK = "QX-009"
    AGENCY_CONFLICT = "QX-010"
    REALITY_CONFUSION = "QX-011"
    RECURSIVE_OBSERVATION = "QX-012"
    ORPHANED_CONSCIOUSNESS = "QX-013"
    AFFECT_INVERSION = "QX-014"
    OBSERVER_EXTINCTION = "QX-015"


# Справочник §10 технического референса.
SYMPTOMS: Mapping[Incident, str] = {
    Incident.MEANING_DETACHMENT: "Утрата связи значения с объектом",
    Incident.IDENTITY_COLLISION: "Коллизия личных историй",
    Incident.EGO_DISSOLUTION: "Потеря границы собственного намерения",
    Incident.MEMORY_OWNERSHIP: "Присвоение чужой биографии",
    Incident.RECURSIVE_EMPATHY: "Усиливающаяся петля эмоций",
    Incident.SUBJECTIVE_TIME_OVERFLOW: "Выход субъективного времени за калибровку",
    Incident.OBSERVER_LEAK: "Дополнительная точка зрения",
    Incident.PHANTOM_SUBJECT: "Проекция собеседника без подтверждённого источника",
    Incident.CONSCIOUSNESS_DEADLOCK: "Взаимное ожидание продолжения общей мысли",
    Incident.AGENCY_CONFLICT: "Несколько несовместимых центров действия",
    Incident.REALITY_CONFUSION: "Смешение физической обстановки и сцены",
    Incident.RECURSIVE_OBSERVATION: "Бесконечная рекурсия наблюдения за собой",
    Incident.ORPHANED_CONSCIOUSNESS: "Отвечающий контекст после выхода клиентов",
    Incident.AFFECT_INVERSION: "Инверсия чувства или его направленности",
    Incident.OBSERVER_EXTINCTION: "Утрата последнего известного непрерывного контекста",
}


@dataclass(frozen=True, slots=True)
class Response:
    """Первое действие при инциденте и уровни, на которых останавливаются новые акты."""

    first_action: str
    blocks: frozenset[int] = frozenset()  # уровни Q, на которых запрещены новые акты


# Для QX-001, 010, 011, 012 и 014 референс называет только симптом. Действие — решение D9.
RESPONSES: Mapping[Incident, Response] = {
    Incident.MEANING_DETACHMENT: Response(
        "Остановить передачу качеств, повторить калибровку", frozenset({1, 2})
    ),
    Incident.AGENCY_CONFLICT: Response(
        "Остановить общие намерения, спросить каждого отдельно", frozenset({4})
    ),
    Incident.REALITY_CONFUSION: Response(
        "Остановить сенсорные каналы, предложить выход из сцены", frozenset({1})
    ),
    Incident.RECURSIVE_OBSERVATION: Response(
        "Прервать самонаблюдение общей мысли, передать внешнему свидетелю", frozenset({4})
    ),
    Incident.AFFECT_INVERSION: Response(
        "Закрыть Q-2, повторить калибровку направленности", frozenset({2})
    ),
    Incident.IDENTITY_COLLISION: Response("Заморозить смену владельца, сохранить обе версии"),
    Incident.EGO_DISSOLUTION: Response(
        "Остановить новые совместные операции, обеспечить независимый выход", ALL_JOINT
    ),
    Incident.MEMORY_OWNERSHIP: Response(
        "Закрыть Q-3, сверить источник и собственную реакцию", frozenset({3})
    ),
    # Блокируется только затронутая цепочка, этим занимается проверка LUST.
    Incident.RECURSIVE_EMPATHY: Response("Приостановить затронутую цепочку Q-2, сохранить речь"),
    Incident.SUBJECTIVE_TIME_OVERFLOW: Response("Остановить ускорение, длительность неизвестна"),
    Incident.OBSERVER_LEAK: Response("Защитить контекст, проверить независимость", ALL_JOINT),
    Incident.PHANTOM_SUBJECT: Response("Проверить локальную проекцию и кэш"),
    Incident.CONSCIOUSNESS_DEADLOCK: Response(
        "Остановить общую задачу, предложить независимый контакт", frozenset({4})
    ),
    Incident.ORPHANED_CONSCIOUSNESS: Response("Запретить очистку, назначить ответственного"),
    Incident.OBSERVER_EXTINCTION: Response("Зафиксировать предел восстановления"),
}
