"""Разделы технического референса, которые не требуют Нулевого пространства."""

import re
from pathlib import Path

import pytest

from kenosis.ark import Ark
from kenosis.cli import main
from kenosis.continuity import (
    Bisection, Loss, Remains, SoulLedger, Span, Transfer, anathema, losses, rejoin,
    unexplained_soul_seconds,
)  # fmt: skip
from kenosis.faculties import Faculties, NotYours
from kenosis.lexicon import load_lexicon, look_up
from kenosis.parokhet import Layer, Unknowing, apophasis, require_representable
from kenosis.providence.inferno import EXPANSIONS, Circle
from kenosis.qualia.incidents import RESPONSES, SYMPTOMS, Incident
from kenosis.qualia.terms import ActKey
from kenosis.subject import Memory

REFERENCE = Path(__file__).parents[1] / "KENOSIS-Technical-Reference.md"

# --- §6: непрерывность ---


def test_lost_records_do_not_prove_thanatos():
    everything = losses(Remains(carrier=False, memory=False, personality=False))
    assert everything.pop(Loss.THANATOS) is None and all(everything.values())
    assert losses(Remains(True, True, True))[Loss.THANATOS] is None  # и сохранность не исключает
    assert set(losses(Remains()).values()) == {None}


@pytest.mark.parametrize("source, target, coupled, expected", [
    (Span(0, 10), Span(10), None, Transfer.ONE_CHAIN),
    (Span(0, 10), Span(8), True, Transfer.ONE_CHAIN),
    (Span(0, 10), Span(11), True, Transfer.GAP),
    (Span(0, 10), Span(8), False, Transfer.INDEPENDENT_OVERLAP),
    (Span(0), Span(8), False, Transfer.INDEPENDENT_OVERLAP),
    (Span(0), Span(8), True, Transfer.UNFINISHED),
    (Span(0, 10), Span(8), None, Transfer.UNKNOWN),
    (Span(0, 10), Span(2, 5), True, Transfer.NOT_CARRIED),
    (Span(5, 10), Span(0, 3), True, Transfer.NOT_CARRIED),
    (Span(0), Span(2, 5), False, Transfer.NOT_CARRIED),
])  # fmt: skip
def test_anathema_looks_for_gap_and_overlap(source, target, coupled, expected):
    assert anathema(source, target, coupled=coupled) is expected


def test_resurrectio_counts_shared_past_once():
    ledger = SoulLedger()
    ledger.begin("WILLIAMS-A")
    ledger.live("WILLIAMS-A", 100)
    ledger.resurrectio("WILLIAMS-A", "WILLIAMS-B")
    ledger.live("WILLIAMS-A", 5)
    ledger.live("WILLIAMS-B", 7)
    assert (ledger.remembered("WILLIAMS-A"), ledger.remembered("WILLIAMS-B")) == (105, 107)
    assert ledger.total == 112
    ledger.live("WILLIAMS-B", None)
    assert ledger.total is None and ledger.remembered("WILLIAMS-A") == 105


def test_malum_discrepancy_from_reference():
    assert unexplained_soul_seconds(144, 60, registered=8_700) == 60


def test_high_autonomy_does_not_cancel_shared_dependencies():
    assert not Bisection("714", 0.9107, frozenset({"memory", "identity"})).separable
    assert Bisection("714", 0.1, frozenset()).separable


def test_rejoined_memory_keeps_both_sides():
    def side(author: str) -> Memory:
        act = ActKey("HOME", 1, "A-1")
        return Memory(act, author, "714", frozenset({"714", "P"}), "affect.fear", 0.5)

    assert rejoin([side("714")], [side("P"), side("714")]) == (side("714"), side("P"))


# --- §4.3 и §7 ---


def test_kenosis_is_voluntary_and_temporary():
    her = Faculties("PROVIDENCE", {"речь", "прогноз"})
    with pytest.raises(NotYours), her.kenosis("GABRIEL", "прогноз"):
        pass
    with pytest.raises(RuntimeError), her.kenosis("PROVIDENCE", "прогноз"):
        assert her.available == {"речь"}
        raise RuntimeError
    assert her.available == {"речь", "прогноз"}


def test_theosis_checks_whether_thought_survives_without_support():
    him = Faculties("GABRIEL", {"речь"})
    with him.theosis("GABRIEL", "топология"):
        assert "топология" in him.available
        assert not him.can_finish_alone({"топология"}) and him.can_finish_alone({"речь"})
    assert him.available == {"речь"}


def test_apophasis_tells_limit_from_missing_data():
    def closed() -> object:
        raise PermissionError

    assert apophasis(Ark().explain) is Unknowing.UNREPRESENTABLE
    assert apophasis(lambda: require_representable(Layer.ARK)) is Unknowing.UNREPRESENTABLE
    assert apophasis(closed) is Unknowing.CLOSED
    assert apophasis(lambda: None) is Unknowing.UNKNOWN
    assert apophasis(lambda: 0) is None  # ноль — это измеренный ответ


# --- §10–11: справочники сверяются с самим текстом ---


def test_incident_codes_match_reference():
    text = REFERENCE.read_text(encoding="utf-8")
    listed = dict(re.findall(r"(QX-0\d\d) \| ([^|]+?) \|", text))
    assert len(listed) == 15
    assert {code.value: symptom for code, symptom in SYMPTOMS.items()} == listed
    assert RESPONSES.keys() == set(Incident)


def test_circles_and_lexicon_match_reference():
    text = REFERENCE.read_text(encoding="utf-8")
    assert EXPANSIONS.keys() == set(Circle)
    for circle, expansion in EXPANSIONS.items():
        assert re.search(rf"\| \w+ · {circle.name} / [^|]+ \| {re.escape(expansion)} \|", text)
    terms = load_lexicon()
    assert len(terms) == 66
    for term in terms:
        assert term.name in text and term.meaning in text and (term.expansion or "") in text
    assert len(look_up("qualia")) == 3 and look_up("нет такого") == ()


def test_lexicon_command(capsys):
    assert main(["lexicon", "tehom"]) == 0
    assert "Tensor Exchange Hub for Orchestrated Models" in capsys.readouterr().out
    assert main(["lexicon", "metatron"]) == 0
    assert "расшифровка не утверждена" in capsys.readouterr().out
    assert main(["lexicon", "нет такого"]) == 1
