"""Command line: how many questions a comparison needs, or how small a loss a run can show.

python -m howmany --differ 8.2 --loss 3.2 --questions 200
python -m howmany --differ 8.2 --questions 1034
"""

import argparse
import math
import sys

from howmany.power import LEVEL, MOST_QUESTIONS, POWER, detectable_loss, power, questions_needed

# The command line takes and prints shares in percent and losses in points; the functions take
# parts of one.
PERCENT = 100


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m howmany",
        description=(
            "Plan the comparison of two versions of a model on the same questions with the exact "
            "sign test: how many questions show a given loss, or how small a loss a run can show."
        ),
    )
    parser.add_argument(
        "--differ",
        type=float,
        required=True,
        metavar="PERCENT",
        help="share of questions the two versions answer differently, in percent (a pilot run measures it)",
    )
    parser.add_argument("--loss", type=float, metavar="POINTS", help="drop in accuracy to find, in points")
    parser.add_argument("--questions", type=int, metavar="N", help="number of questions in a run")
    parser.add_argument(
        "--level", type=float, default=LEVEL, help=f"the sign test must land below this (default {LEVEL:g})"
    )
    parser.add_argument(
        "--power", type=float, default=POWER, help=f"wanted chance of seeing the loss (default {POWER:g})"
    )
    return parser


def _check(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse impossible plans in the units the user typed, before any computing."""
    if args.loss is None and args.questions is None:
        parser.error("give --loss, --questions or both")
    if not 0 < args.differ <= PERCENT:
        parser.error(f"--differ must be above 0 and at most {PERCENT}, not {args.differ:g}")
    if args.loss is not None and not 0 < args.loss <= args.differ:
        parser.error(f"--loss must be above 0 and at most --differ ({args.differ:g}), not {args.loss:g}")
    if args.questions is not None and not 1 <= args.questions <= MOST_QUESTIONS:
        parser.error(f"--questions must be between 1 and {MOST_QUESTIONS:,}, not {args.questions:,}")
    for name in ("level", "power"):
        if not 0 < getattr(args, name) < 1:
            parser.error(f"--{name} must be above 0 and below 1, not {getattr(args, name):g}")


def _percent(share: float) -> str:
    return f"{PERCENT * share:.1f} %"


def _plan(args: argparse.Namespace) -> list[str]:
    differ = args.differ / PERCENT
    setting = f"sign test below {args.level:g}, {args.differ:g} % of questions answered differently"
    if args.loss is None:
        loss = detectable_loss(args.questions, differ, args.level, args.power)
        if loss is None:
            return [
                f"At {args.questions:,} questions no loss is seen with a chance of {_percent(args.power)},",
                f"  not even losing every differing question ({setting}).",
            ]
        # Rounded up, so that the printed loss is seen with at least the wanted chance.
        points = math.ceil(PERCENT * loss * 10) / 10
        return [
            f"Smallest loss seen with a chance of {_percent(args.power)} at {args.questions:,} questions: "
            f"{points:.1f} points",
            f"  ({setting}).",
        ]
    loss = args.loss / PERCENT
    needed = questions_needed(differ, loss, args.level, args.power)
    lines = [
        f"Questions needed: {'more than ' + format(MOST_QUESTIONS, ',') if needed is None else format(needed, ',')}",
        f"  for a chance of {_percent(args.power)} to see a loss of {args.loss:g} points",
        f"  ({setting}).",
    ]
    if args.questions is not None:
        chance = power(args.questions, differ, loss, args.level)
        lines.append(f"At {args.questions:,} questions the chance is {_percent(chance)}.")
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    _check(parser, args)
    print("\n".join(_plan(args)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
