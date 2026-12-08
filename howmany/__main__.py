# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Zuhal Karadavut

"""Command line: how many questions a comparison needs, or how small a loss a run can show.

python -m howmany --from 59 26 1034 --questions 200
python -m howmany --from 59 26 1034 --loss 2.6 --questions 200
python -m howmany --differ 8.2 --loss 3.2 --questions 200
python -m howmany --differ 8.2 --questions 1034
python -m howmany --from 59 26 1034 --cluster-size 20
python -m howmany --from 59 26 1034 --design-effect 2 --questions 200
"""

import argparse
import math
import sys

from howmany.power import (
    LEVEL,
    MOST_QUESTIONS,
    POWER,
    cluster_design_effect,
    detectable_loss,
    power,
    questions_needed,
)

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
    shares = parser.add_mutually_exclusive_group(required=True)
    shares.add_argument(
        "--differ",
        type=float,
        metavar="PERCENT",
        help="share of questions the two versions answer differently, in percent (a pilot run measures it)",
    )
    shares.add_argument(
        "--from",
        dest="counts",
        type=int,
        nargs=3,
        metavar=("LOST", "GAINED", "QUESTIONS"),
        help=(
            "the counts of a finished run (sets differ rate unrounded; pair with --loss to plan for a target loss "
            "instead of the measured one)"
        ),
    )
    parser.add_argument("--loss", type=float, metavar="POINTS", help="drop in accuracy to find, in points")
    parser.add_argument("--questions", type=int, metavar="N", help="number of questions in a run")
    parser.add_argument(
        "--level", type=float, default=LEVEL, help=f"the sign test must land below this (default {LEVEL:g})"
    )
    parser.add_argument(
        "--power", type=float, default=POWER, help=f"wanted chance of seeing the loss (default {POWER:g})"
    )
    parser.add_argument(
        "--design-effect",
        type=float,
        default=None,
        help="scale the question count by Kish's design effect (default 1, questions independent)",
    )
    parser.add_argument(
        "--cluster-size",
        type=int,
        metavar="QUESTIONS",
        help="questions that share one database and fail together; the design effect equals this size",
    )
    return parser


def _take_counts(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Set the differ rate from a run's counts, and the loss too when --loss is omitted."""
    lost, gained, asked = args.counts
    if asked <= 0 or min(lost, gained) < 0 or lost + gained > asked:
        parser.error(f"--from needs LOST and GAINED from 0 up to QUESTIONS together, not {lost} {gained} {asked}")
    if args.loss is None:
        if lost <= gained:
            parser.error(f"--from needs more lost than gained questions, a loss to plan for, not {lost} and {gained}")
        args.loss = PERCENT * (lost - gained) / asked
        args.loss_from_counts = True
    args.differ = PERCENT * (lost + gained) / asked


def _check(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse impossible plans in the units the user typed, before any computing."""
    args.loss_from_counts = False
    if args.counts is not None:
        _take_counts(parser, args)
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
    _check_cluster(parser, args)


def _check_cluster(parser: argparse.ArgumentParser, args: argparse.Namespace) -> None:
    """Refuse a design effect that would shrink the plan, and refuse setting both adjustments."""
    if args.design_effect is not None and args.cluster_size is not None:
        parser.error("give --design-effect or --cluster-size, not both")
    if args.cluster_size is not None and args.cluster_size < 1:
        parser.error(f"--cluster-size must hold at least 1 question, not {args.cluster_size}")
    if args.design_effect is not None and (not math.isfinite(args.design_effect) or args.design_effect < 1):
        parser.error(f"--design-effect must be at least 1, not {args.design_effect:g}")


def _design_effect(args: argparse.Namespace) -> float:
    """The multiplier for this plan. Unset means questions are independent."""
    if args.cluster_size is not None:
        return cluster_design_effect(args.cluster_size)
    if args.design_effect is not None:
        return float(args.design_effect)
    return 1.0


def _percent(share: float) -> str:
    return f"{PERCENT * share:.1f} %"


def _described(args: argparse.Namespace) -> tuple[str, str | None]:
    """How the plan names its inputs: counts as counts, percent and points as typed."""
    if args.counts is not None:
        lost, gained, asked = args.counts
        answered = f"{lost + gained:,} of {asked:,} questions answered differently"
        if args.loss_from_counts:
            return answered, f"{args.loss:.1f} points ({lost - gained:,} of {asked:,} questions)"
        return answered, f"{args.loss:g} points"
    loss = None if args.loss is None else f"{args.loss:g} points"
    return f"{args.differ:g} % of questions answered differently", loss


def _cluster_note(args: argparse.Namespace) -> str:
    """Empty when the plan is independent, so the default lines stay as published."""
    if args.cluster_size is not None and args.cluster_size > 1:
        return f", cluster size {args.cluster_size}"
    if args.design_effect is not None and args.design_effect != 1:
        return f", design effect {args.design_effect:g}"
    return ""


def _plan(args: argparse.Namespace) -> list[str]:
    differ = args.differ / PERCENT
    effect = _design_effect(args)
    answered, loss_named = _described(args)
    setting = f"sign test below {args.level:g}, {answered}{_cluster_note(args)}"
    if args.loss is None:
        loss = detectable_loss(args.questions, differ, args.level, args.power, design_effect=effect)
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
    needed = questions_needed(differ, loss, args.level, args.power, design_effect=effect)
    lines = [
        f"Questions needed: {'more than ' + format(MOST_QUESTIONS, ',') if needed is None else format(needed, ',')}",
        f"  for a chance of {_percent(args.power)} to see a loss of {loss_named}",
        f"  ({setting}).",
    ]
    if args.questions is not None:
        chance = power(args.questions, differ, loss, args.level, design_effect=effect)
        lines.append(f"At {args.questions:,} questions the chance is {_percent(chance)}.")
    if args.loss_from_counts:
        lines.append(
            "Note: this plans for the measured loss of the same run, which tends to understate the sample size "
            "needed; pass --loss with the smallest loss that would matter."
        )
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    _check(parser, args)
    print("\n".join(_plan(args)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
