# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Zuhal Karadavut

import itertools
import math
from collections.abc import Callable

import pytest

from howmany import power as power_module
from howmany.power import (
    LOSS_RESOLUTION,
    MOST_QUESTIONS,
    _at_least,
    _binomial,
    cluster_design_effect,
    detectable_loss,
    lost_needed,
    power,
    questions_needed,
    sign_test,
)

# The full accuracy run of sql-under-compression: f16 against q4_k_m on 1,034 Spider questions,
# 85 answered differently, 59 of them lost and 26 gained.
DIFFER = 85 / 1034
LOSS = (59 - 26) / 1034


def test_sign_test_gives_the_published_p_values() -> None:
    # sql-under-compression: q4_k_m in the full run (release v1.0.0) and in the 200-question run
    # (README, Limits), then q5_k_m and q8_0 in the full run's table.
    assert round(sign_test(59, 26), 5) == 0.00045
    assert round(sign_test(9, 5), 3) == 0.424
    assert round(sign_test(14, 20), 3) == 0.392
    assert sign_test(6, 5) == 1.0
    assert sign_test(0, 0) == 1.0


def test_lost_needed_gives_the_published_thresholds() -> None:
    # sql-under-compression README, Limits: at least 10 to 1 of 11, 24 to 10 of 34, 53 to 32 of 85.
    assert [lost_needed(differing, 0.05) for differing in (11, 34, 85)] == [10, 24, 53]


@pytest.mark.parametrize("level", [0.001, 0.01, 0.05, 0.1, 0.5])
def test_lost_needed_equals_a_scan_with_the_sign_test(level: float) -> None:
    for differing in range(300):
        scanned = None
        for gained in range(differing // 2 + 1):
            if sign_test(differing - gained, gained) >= level:
                break
            scanned = differing - gained
        assert lost_needed(differing, level) == scanned, differing


def _enumerated_power(questions: int, differ: float, loss: float, level: float) -> float:
    """Sum over every outcome (lost, gained, the rest) of a run, without the module's walks."""
    lost_chance, gained_chance = (differ + loss) / 2, (differ - loss) / 2
    return math.fsum(
        math.comb(questions, lost)
        * math.comb(questions - lost, gained)
        * lost_chance**lost
        * gained_chance**gained
        * (1 - differ) ** (questions - lost - gained)
        for lost in range(questions + 1)
        for gained in range(questions - lost + 1)
        if lost > gained and sign_test(lost, gained) < level
    )


@pytest.mark.parametrize("level", [0.05, 0.2])
@pytest.mark.parametrize(
    ("differ", "loss"), [(0.08, 0.03), (0.3, 0.1), (0.5, 0.0), (0.2, 0.2), (1.0, 0.4), (0.05, 0.01)]
)
@pytest.mark.parametrize("questions", [1, 5, 12, 30, 47])
def test_power_equals_the_sum_over_every_outcome(questions: int, differ: float, loss: float, level: float) -> None:
    expected = _enumerated_power(questions, differ, loss, level)
    assert power(questions, differ, loss, level) == pytest.approx(expected, abs=1e-12)


@pytest.mark.parametrize(
    ("n", "p"), [(1, 0.3), (50, 0.001), (1034, DIFFER), (100_000, 0.5), (100_000, 0.999), (7, 0.999_999)]
)
def test_the_walk_over_the_binomial_leaves_out_nothing_that_counts(n: int, p: float) -> None:
    # Not 1e-12: at 100,000 questions the logarithm of the largest term alone is off by up to 3e-10.
    assert math.fsum(chance for _, chance in _binomial(n, p)) == pytest.approx(1.0, abs=1e-9)


@pytest.mark.parametrize("p", [0.2, 0.5, 0.9])
@pytest.mark.parametrize("n", [10, 60])
def test_at_least_equals_a_direct_sum(n: int, p: float) -> None:
    for smallest in range(1, n + 1):
        direct = math.fsum(math.comb(n, k) * p**k * (1 - p) ** (n - k) for k in range(smallest, n + 1))
        assert _at_least(smallest, n, p) == pytest.approx(direct, abs=1e-12)


def test_with_no_loss_the_power_stays_below_half_the_level() -> None:
    for questions in (10, 100, 1000, 5000):
        assert power(questions, 0.1, 0.0) < 0.05 / 2


def test_the_power_grows_with_the_loss() -> None:
    chances = [power(500, 0.1, points / 100) for points in range(11)]
    assert chances == sorted(chances)


def test_200_questions_had_a_poor_chance_to_see_the_loss_and_1034_a_good_one() -> None:
    assert power(200, DIFFER, LOSS) == pytest.approx(0.2690, abs=5e-5)
    assert power(1034, DIFFER, LOSS) == pytest.approx(0.9427, abs=5e-5)


def test_the_power_gives_the_table_in_the_article_on_the_same_run() -> None:
    # huggingface.co/blog/ZuhalSicim/4-bit-loss-200-questions-could-not-see, "runs that show the loss"
    table = {100: 11, 200: 27, 400: 54, 600: 75, 800: 87, 1034: 94}
    assert {questions: round(100 * power(questions, DIFFER, LOSS)) for questions in table} == table
    assert questions_needed(DIFFER, LOSS) == 668


def test_the_default_plan_stays_independent() -> None:
    # 59 lost, 26 gained, 1,034 asked. A design effect of 1 is that same plan.
    assert power(200, DIFFER, LOSS) == pytest.approx(0.2690, abs=5e-5)
    assert questions_needed(DIFFER, LOSS) == 668
    assert power(200, DIFFER, LOSS, design_effect=1) == power(200, DIFFER, LOSS)
    assert questions_needed(DIFFER, LOSS, design_effect=1) == 668
    assert questions_needed(DIFFER, LOSS, design_effect=cluster_design_effect(1)) == 668


def test_a_cluster_adjustment_increases_the_question_count() -> None:
    # Design effect 2: 200 questions carry the information of 100, and the 80 % plan doubles.
    assert questions_needed(DIFFER, LOSS, design_effect=2) == 1_336
    assert power(1_336, DIFFER, LOSS, design_effect=2) >= 0.8 > power(1_335, DIFFER, LOSS, design_effect=2)
    assert power(200, DIFFER, LOSS, design_effect=2) == power(100, DIFFER, LOSS)
    assert power(200, DIFFER, LOSS, design_effect=2) < power(200, DIFFER, LOSS)
    # Twenty questions that share a database and fail together count as one.
    assert cluster_design_effect(20) == 20.0
    assert questions_needed(DIFFER, LOSS, design_effect=cluster_design_effect(20)) == 13_360
    assert power(13_360, DIFFER, LOSS, design_effect=20) >= 0.8 > power(13_359, DIFFER, LOSS, design_effect=20)
    assert power(200, DIFFER, LOSS, design_effect=20) == power(10, DIFFER, LOSS)
    assert power(19, DIFFER, LOSS, design_effect=20) == 0.0
    # floor(200 / 1.5) is 133, and the 80 % plan is the independent 668 scaled by 1.5.
    assert power(200, DIFFER, LOSS, design_effect=1.5) == power(133, DIFFER, LOSS)
    assert questions_needed(DIFFER, LOSS, design_effect=1.5) == 1_002
    assert detectable_loss(400, DIFFER, design_effect=2) == detectable_loss(200, DIFFER)
    assert detectable_loss(10, DIFFER, design_effect=20) is None
    assert questions_needed(DIFFER, LOSS, design_effect=1_000) is None


def test_decimal_design_effect_keeps_exact_whole_question_boundaries() -> None:
    target = power(100, 0.5, 0.1)
    assert power(110, 0.5, 0.1, design_effect=1.1) == target
    assert power(109, 0.5, 0.1, design_effect=1.1) == power(99, 0.5, 0.1)
    assert questions_needed(0.5, 0.1, target=target, design_effect=1.1) == 110


def test_cluster_adjustment_does_not_reject_when_cap_lands_in_a_sawtooth_dip() -> None:
    needed = questions_needed(1.0, 0.8, level=0.05, target=0.85, design_effect=7_000)
    assert needed == 84_000
    assert power(needed, 1.0, 0.8, level=0.05, design_effect=7_000) >= 0.85
    assert power(needed - 1, 1.0, 0.8, level=0.05, design_effect=7_000) < 0.85

    needed_95 = questions_needed(0.95, 0.73, level=0.05, target=0.8, design_effect=7_100)
    assert needed_95 == 92_300
    assert power(needed_95, 0.95, 0.73, level=0.05, design_effect=7_100) >= 0.8
    assert power(needed_95 - 1, 0.95, 0.73, level=0.05, design_effect=7_100) < 0.8

    needed_earlier = questions_needed(0.95, 0.285, level=0.5, target=0.46, design_effect=9_000)
    assert needed_earlier == 63_000
    assert power(needed_earlier, 0.95, 0.285, level=0.5, design_effect=9_000) >= 0.46
    assert power(needed_earlier - 1, 0.95, 0.285, level=0.5, design_effect=9_000) < 0.46


def test_a_cluster_adjustment_refuses_a_smaller_plan() -> None:
    with pytest.raises(ValueError, match="design effect must be at least 1"):
        power(10, 0.1, 0.01, design_effect=0.5)
    with pytest.raises(ValueError, match="design effect must be at least 1"):
        questions_needed(0.1, 0.01, design_effect=math.inf)
    with pytest.raises(ValueError, match="design effect must be at least 1"):
        detectable_loss(10, 0.1, design_effect=math.nan)
    with pytest.raises(ValueError, match="database cluster must hold at least 1"):
        cluster_design_effect(0)
    # Wiping the sample out does not skip the checks an independent run would make.
    with pytest.raises(ValueError, match="differ rate must be"):
        power(10, 0.0, 0.0, design_effect=20)
    with pytest.raises(ValueError, match="differ rate must be"):
        detectable_loss(10, 0.0, design_effect=20)


@pytest.mark.parametrize(
    ("differ", "loss"), [(DIFFER, LOSS), (0.07, 0.02), (0.3, 0.05), (0.02, 0.01), (0.5, 0.1), (0.75, 0.2)]
)
def test_questions_needed_is_the_first_size_a_scan_finds(differ: float, loss: float) -> None:
    scanned = next(n for n in itertools.count(1) if power(n, differ, loss) >= 0.8)
    assert questions_needed(differ, loss) == scanned


@pytest.mark.parametrize(("differ", "loss", "needed", "smaller"), [(1.0, 0.3, 97, 90), (0.95, 0.73, 15, 13)])
def test_from_80_percent_differing_the_power_can_drop_and_a_smaller_run_be_enough(
    differ: float, loss: float, needed: int, smaller: int
) -> None:
    assert questions_needed(differ, loss) == needed
    assert power(needed, differ, loss) >= 0.8 > power(needed - 1, differ, loss)
    assert power(smaller, differ, loss) >= 0.8


def test_questions_needed_gives_up_at_the_largest_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(power_module, "MOST_QUESTIONS", 1000)
    assert questions_needed(DIFFER, LOSS) == 668
    assert questions_needed(0.07, 0.02) is None


def test_detectable_loss_is_where_the_power_reaches_the_target() -> None:
    loss = detectable_loss(200, DIFFER)
    assert loss is not None
    assert power(200, DIFFER, loss) >= 0.8 > power(200, DIFFER, loss - LOSS_RESOLUTION)
    assert round(100 * loss, 1) == 5.8


def test_detectable_loss_is_none_when_losing_every_differing_question_is_not_enough() -> None:
    assert detectable_loss(20, 0.02) is None


def test_detectable_loss_is_zero_when_no_loss_is_needed() -> None:
    # With no loss the power is at most half the level, so only a target that low is reached.
    assert detectable_loss(2000, 0.5, level=0.5, target=0.2) == 0.0


def test_a_loss_too_small_to_see_ends_quickly_with_none() -> None:
    assert questions_needed(0.3, 0.001) is None


@pytest.mark.parametrize(
    ("call", "message"),
    [
        (lambda: power(0, 0.1, 0.01), "between 1 and 100,000 questions"),
        (lambda: power(MOST_QUESTIONS + 1, 0.1, 0.01), "between 1 and 100,000 questions"),
        (lambda: power(10, 0.0, 0.0), "differ rate must be"),
        (lambda: power(10, 0.1, 0.2), "cannot lose more questions than differ"),
        (lambda: power(10, 0.1, -0.01), "loss must be"),
        (lambda: power(10, 0.1, 0.01, level=1.0), "level must be"),
        (lambda: questions_needed(0.1, 0.01, target=1.0), "wanted power must be"),
        (lambda: detectable_loss(0, 0.1), "between 1 and 100,000 questions"),
        (lambda: lost_needed(-1, 0.05), "cannot split"),
        (lambda: sign_test(-1, 2), "cannot test"),
    ],
)
def test_impossible_inputs_are_refused(call: Callable[[], object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        call()
