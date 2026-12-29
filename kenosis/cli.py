"""Командная строка: список сценариев, запуск, консоль."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

from kenosis.console import converse
from kenosis.lexicon import look_up
from kenosis.scenarios import SCENARIOS, Stage
from kenosis.terminal import terminal_writer


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stdin):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # консоль Windows по умолчанию не UTF-8
    colors = argparse.ArgumentParser(add_help=False)
    colors.add_argument("--color", choices=("auto", "always", "never"),
                        default=argparse.SUPPRESS, help="цвет вывода (по умолчанию auto)")
    parser = argparse.ArgumentParser(prog="kenosis", parents=[colors],
                                     description="Провиденс, QUALIA, Нулевые пространства")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list", parents=[colors], help="показать сценарии")
    run = commands.add_parser("run", parents=[colors], help="разыграть сценарии")
    run.add_argument("names", nargs="+", choices=[*SCENARIOS, "all"], metavar="имя|all")
    commands.add_parser("console", parents=[colors], help="войти в Белый океан Габриэлом")
    observe = commands.add_parser("observe", parents=[colors], help="запустить Нулевое пространство и управлять им извне")
    observe.add_argument("--ark", action="store_true", help="сценарий «У Завесы»")
    observe.add_argument("--live", action="store_true", help="отправлять события в API вместо локальной демонстрации")
    observe.add_argument("--sonnet", action="store_true",
                         help="с --live использовать платный Claude Sonnet 5.6 для обоих голосов")
    observe.add_argument("--rounds", type=int, choices=range(1, 11), metavar="N",
                         help="без ввода с клавиатуры, по N запросов на голос (1–10)")
    lexicon = commands.add_parser("lexicon", parents=[colors], help="словарь Плеромы")
    lexicon.add_argument("term", nargs="?", default="", help="часть имени, например tehom")
    args = parser.parse_args(argv)
    write = terminal_writer(getattr(args, "color", "auto"))
    stage = Stage(write)

    if args.command == "list":
        stage.rows((s.name, s.title) for s in SCENARIOS.values())
    elif args.command == "run":
        for name in SCENARIOS if "all" in args.names else args.names:
            write(f"\n═══ {SCENARIOS[name].title} ═══")
            SCENARIOS[name].run(stage)
    elif args.command == "observe":
        from kenosis.observer import observe_session
        try:
            if not asyncio.run(observe_session(stage, live=args.live, ark=args.ark,
                                               rounds=args.rounds, sonnet=args.sonnet)):
                return 1
        except ValueError as error:
            parser.error(str(error))
    elif args.command == "lexicon":
        found = look_up(args.term)
        for term in found:
            write(f"{term.name}\n    {term.expansion or 'буквенная расшифровка не утверждена'}\n    {term.meaning}")
        if not found:
            write(f"В словаре нет имени «{args.term}».")
            return 1
    else:
        asyncio.run(converse(stage=stage))
    return 0
