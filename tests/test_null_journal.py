"""Журнал Белого океана в живой консоли."""

import asyncio
import re

from kenosis.clocks import run_virtual
from kenosis.console import converse
from kenosis.scenarios import Stage


def _session(*commands: tuple[int, str]) -> tuple[str, str, str]:
    lines: list[str] = []
    script = iter((*commands, (0, "уйти")))
    boundaries: list[int] = []

    async def ask() -> str:
        delay, command = next(script)
        await asyncio.sleep(delay)
        if command in ("журнал", "уйти"):
            boundaries.append(len(lines))
        return command

    run_virtual(converse(ask, Stage(lines.append)))
    start, end = boundaries
    return "\n".join(lines[:start]), "\n".join(lines[start:end]), "\n".join(lines[end:])


def test_journal_separates_telemetry_from_speech() -> None:
    speech = "расскажи про китов"
    before, journal, _ = _session((0, "коснуться"), (0, speech), (2, "журнал"))
    assert "Рассказы о китах" in before
    assert "Я вижу круги" in before
    assert speech not in journal
    assert "Рассказы о китах" not in journal
    assert "Я вижу круги" not in journal
    blocks = re.findall(r"```text\n(.*?)```", journal, re.DOTALL)
    assert len(blocks) == 3
    assert "DEMO-042" in blocks[0]
    assert "water-3" in "\n".join(blocks).lower()


def test_lost_receipt_leaves_act_in_doubt() -> None:
    _, journal, _ = _session((0, "обрыв"), (0, "разделить холод"), (6, "журнал"))
    assert re.search(r"ACT STATUS: +IN_DOUBT", journal)
    assert "[WARN]   A-1 / PROVIDENCE / Receipt unavailable" in journal


def test_admitted_act_still_waiting_for_receipts() -> None:
    _, journal, _ = _session((1, "разделить холод"), (1, "журнал"))
    assert "+00:01.000   [INFO]   G-1 / REVISION 1 proposed" in journal
    assert re.search(r"ACT STATUS: +ADMITTED", journal)
    assert "IN_DOUBT" not in journal
    assert "Receipt unavailable" not in journal


def test_exit_closes_only_gabriels_transport() -> None:
    _, _, summary = _session((0, "журнал"))
    assert re.search(r"GABRIEL TRANSPORT\s+CLOSED\b", summary)
    assert re.search(r"REMAINING CANDIDATES\s+1\b", summary)
    assert "PROTECT" in summary
