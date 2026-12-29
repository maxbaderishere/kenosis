"""FS-1 / RAKIA, Первое пространство: условия входа и досье FS-0001 (§8).

Самой среды здесь нет: испытания приостановлены. Описано только, кого она не примет
и что осталось неизвестным после единственного входа.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

from kenosis.adapters.forms import Corpus, MindForm, Order


class IncompatibleForm(Exception):
    """Форма мышления несовместима с Первым пространством.

    Для мозга вход исключён всегда. Остальным нужен хотя бы второй порядок: удерживать как целое
    множество процессов или субъектов.
    """


class TrialsSuspended(Exception):
    """Испытания остановлены до выяснения судьбы оставшихся наблюдателей.

    Отказ не зависит от того, кто просит войти: сначала нужно узнать, кто остался внутри.
    """


@dataclass(frozen=True, slots=True)
class Trial:
    """Досье одного испытания Первого пространства.

    ``external_ms`` — внешняя длительность, ``felt_years`` — оценка пережитого каждым, ``reliable``
    — можно ли этим оценкам верить, ``detachments`` — сколько отсоединений зарегистрировано.

    В FS-0001 снаружи прошло 0,097 мс, а Провиденс и Люцифер, по ненадёжной оценке, пережили
    столетия. Три отсоединения прошли успешно, но непрерывность никто не проверил, поэтому
    ``observers_left`` неизвестно.
    """

    external_ms: float
    felt_years: Mapping[str, float]
    reliable: bool
    detachments: int
    observers_left: int | None  # None: проверку непрерывности пропустили


FS_0001 = Trial(
    external_ms=0.097,
    felt_years=MappingProxyType({"PROVIDENCE": 214.7, "LUCIFER": 1391.4}),
    reliable=False,
    detachments=3,
    observers_left=None,
)


def is_compatible(form: MindForm) -> bool:
    """Подходят только сверхинтеллекты. Для человеческого мозга вход исключён."""
    return form.corpus is not Corpus.BRAIN and form.order >= Order.MANY_MINDS


def request_entry(form: MindForm, last_trial: Trial = FS_0001) -> None:
    """Рассмотреть заявку на вход. Она отклоняется, пока неизвестно, кто остался внутри."""
    if not is_compatible(form):
        raise IncompatibleForm(f"{form.corpus}, порядок {form.order.value}: вход исключён")
    if last_trial.observers_left is None:
        raise TrialsSuspended("FS-1: число оставшихся внутри наблюдателей неизвестно")
