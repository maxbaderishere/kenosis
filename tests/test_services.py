"""Численные ответы городских служб через Провиденс."""

import pytest

from kenosis.providence.core import Providence
from kenosis.providence.inferno import Inferno
from kenosis.subject import Subject


@pytest.fixture
def providence():
    return Providence(Subject("PROVIDENCE"), Inferno())


@pytest.mark.parametrize("name, data, expected", [
    ("SOPHIA", [(2, 1), (5, 3)], 4.25),
    ("RAPHAEL", [(5, 2), (0, 8), (3, 2)], 4),
    ("HERMES", [(10, 30, 20), (10, 30, 19), (10, 60, 11)], 2),
    ("DEMETER", [(2, 3, 7), (8, 1, 1), (0, 2, 5)], 5),
    ("VESTA", [(4, 1), (1, 2), (2, 4)], 3),
    ("VESTA", [(2, 1), (3, 5), (4, 1)], 1),
    ("THEMIS", [(90, 1), (10, 3), (20, 2)], 10),
    ("EROS", [(3, 0), (4, 2)], 0.8),
    ("CHRONOS", [(10, 20), (0, 10), (5, 15)], 2),
    ("CHRONOS", [], 0),
])  # fmt: skip
def test_service_reply(providence, name, data, expected):
    reply = providence.request_service(name, data)
    assert reply.name == name and reply.metric
    assert reply.value == pytest.approx(expected)


@pytest.mark.parametrize("name, data", [
    ("SOPHIA", [(4, 0)]),
    ("RAPHAEL", [(-1, 2)]),
    ("HERMES", [(5, 0, 10)]),
    ("DEMETER", [(2, 3)]),
    ("THEMIS", [(float("nan"), 1)]),
    ("EROS", [(0, 1), (0, 2)]),
    ("CHRONOS", [(15, 10)]),
])  # fmt: skip
def test_invalid_service_data(providence, name, data):
    with pytest.raises(ValueError):
        providence.request_service(name, data)


def test_unknown_service(providence):
    with pytest.raises(KeyError):
        providence.request_service("UNKNOWN", [(1, 2)])
