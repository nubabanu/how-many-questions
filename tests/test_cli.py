# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Zuhal Karadavut

import re
import shlex
from collections.abc import Iterator
from pathlib import Path

import pytest

from howmany.__main__ import main

README = Path(__file__).parents[1] / "README.md"


def _readme_examples() -> Iterator[tuple[list[str], list[str]]]:
    """Each fenced block of the README that starts with "$ python -m howmany": arguments, printed lines."""
    text = README.read_text(encoding="utf-8")
    for block in re.findall(r"```\n(\$ python -m howmany [^\n]+\n.*?)\n```", text, flags=re.DOTALL):
        command, *printed = block.splitlines()
        yield shlex.split(command.removeprefix("$ python -m howmany ")), printed


def test_the_readme_has_examples() -> None:
    assert len(list(_readme_examples())) >= 4


@pytest.mark.parametrize(("argv", "printed"), list(_readme_examples()))
def test_each_readme_example_prints_what_the_readme_shows(
    argv: list[str], printed: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv) == 0
    assert capsys.readouterr().out.splitlines() == printed


def test_a_loss_too_small_to_plan_for_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--differ", "8.2", "--loss", "0.1"]) == 0
    assert capsys.readouterr().out.startswith("Questions needed: more than 100,000\n")


def test_the_smallest_loss_is_rounded_up_so_the_printed_loss_reaches_the_chance(
    capsys: pytest.CaptureFixture[str],
) -> None:
    # The threshold is 2.912 points; 2.9 points would be seen with a chance below 80 %.
    assert main(["--differ", "8.2", "--questions", "800"]) == 0
    assert "800 questions: 3.0 points" in capsys.readouterr().out


def test_the_default_adjustment_prints_the_independent_plan(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--from", "59", "26", "1034", "--questions", "200"]) == 0
    independent = capsys.readouterr().out
    assert main(["--from", "59", "26", "1034", "--questions", "200", "--design-effect", "1"]) == 0
    assert capsys.readouterr().out == independent
    assert independent.startswith("Questions needed: 668\n")
    assert "At 200 questions the chance is 26.9 %." in independent


def test_a_cluster_adjustment_prints_a_larger_plan(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--from", "59", "26", "1034", "--cluster-size", "20"]) == 0
    assert capsys.readouterr().out.startswith("Questions needed: 13,360\n")
    assert main(["--from", "59", "26", "1034", "--design-effect", "2", "--questions", "200"]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("Questions needed: 1,336\n")
    assert "At 200 questions the chance is 10.6 %." in printed


def test_counts_give_the_same_plan_as_the_unrounded_shares(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--from", "59", "26", "1034"]) == 0
    from_out = capsys.readouterr().out
    assert from_out.startswith("Questions needed: 668\n")
    assert "Note: this plans for the measured loss of the same run" in from_out
    assert "pass --loss with the smallest loss that would matter" in from_out
    assert main(["--differ", str(100 * 85 / 1034), "--loss", str(100 * 33 / 1034)]) == 0
    differ_out = capsys.readouterr().out
    assert differ_out.startswith("Questions needed: 668\n")
    assert "Note:" not in differ_out


def test_from_with_explicit_loss_plans_for_target_loss_without_warning(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--from", "59", "26", "1034", "--loss", "2.6", "--questions", "200"]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("Questions needed: 1,010\n")
    assert "to see a loss of 2.6 points\n" in printed
    assert "85 of 1,034 questions answered differently" in printed
    assert "33 of 1,034" not in printed
    assert "At 200 questions the chance is 17.9 %." in printed
    assert "Note:" not in printed

    # Matches passing the unrounded differ rate explicitly.
    assert main(["--differ", str(100 * 85 / 1034), "--loss", "2.6", "--questions", "200"]) == 0
    assert capsys.readouterr().out.startswith("Questions needed: 1,010\n")

    # Works even when the pilot run had no net loss, because --loss supplies the target.
    assert main(["--from", "26", "26", "1034", "--loss", "2.6"]) == 0
    pilot_out = capsys.readouterr().out
    assert "52 of 1,034 questions answered differently" in pilot_out
    assert "Note:" not in pilot_out


def test_a_run_too_small_for_any_loss_says_so(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--differ", "2", "--questions", "20"]) == 0
    assert "no loss is seen" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--differ", "8.2"], "give --loss, --questions or both"),
        (["--differ", "0", "--loss", "1"], "--differ must be above 0 and at most 100"),
        (["--differ", "120", "--loss", "1"], "--differ must be above 0 and at most 100"),
        (["--differ", "8.2", "--loss", "9"], "--loss must be above 0 and at most --differ"),
        (["--differ", "8.2", "--loss", "0"], "--loss must be above 0 and at most --differ"),
        (["--differ", "8.2", "--questions", "0"], "--questions must be between 1 and 100,000"),
        (["--differ", "8.2", "--questions", "100001"], "--questions must be between 1 and 100,000"),
        (["--differ", "8.2", "--loss", "3", "--level", "0"], "--level must be above 0 and below 1"),
        (["--differ", "8.2", "--loss", "3", "--power", "1"], "--power must be above 0 and below 1"),
        (["--loss", "3"], "one of the arguments --differ --from is required"),
        (["--differ", "8.2", "--from", "59", "26", "1034"], "not allowed with argument --differ"),
        (["--from", "59", "26", "1034", "--loss", "9"], "--loss must be above 0 and at most --differ"),
        (["--from", "0", "0", "0", "--loss", "2"], "--from needs LOST and GAINED from 0 up to QUESTIONS together"),
        (["--from", "0", "0", "1034", "--loss", "2"], "--differ must be above 0 and at most 100"),
        (["--from", "59", "-1", "1034"], "--from needs LOST and GAINED from 0 up to QUESTIONS together"),
        (["--from", "59", "26", "80"], "--from needs LOST and GAINED from 0 up to QUESTIONS together"),
        (["--from", "26", "59", "1034"], "--from needs more lost than gained questions"),
        (["--from", "26", "26", "1034"], "--from needs more lost than gained questions"),
        (["--differ", "8.2", "--loss", "3.2", "--design-effect", "0.5"], "--design-effect must be at least 1"),
        (["--differ", "8.2", "--loss", "3.2", "--design-effect", "nan"], "--design-effect must be at least 1"),
        (["--differ", "8.2", "--loss", "3.2", "--cluster-size", "0"], "--cluster-size must hold at least 1"),
        (
            ["--differ", "8.2", "--loss", "3.2", "--design-effect", "2", "--cluster-size", "4"],
            "give --design-effect or --cluster-size, not both",
        ),
    ],
)
def test_impossible_plans_end_with_a_usage_error(
    argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as stop:
        main(argv)
    assert stop.value.code == 2
    assert message in capsys.readouterr().err
