# SPDX-License-Identifier: Apache-2.0
# Copyright (c) 2026 Zuhal Karadavut

"""Power and sample size of the exact sign test for two versions of a model on the same questions.

Only questions the two versions answer differently enter the sign test: "lost" went from right to
wrong, "gained" from wrong to right. A plan needs two numbers. The differ rate is the share of
questions the versions answer differently; a small pilot run measures it. The loss is the drop in
accuracy to be found, as a share of all questions: (lost - gained) / questions.

With these, the number of differing questions in a run of n questions is binomial with n and the
differ rate, and each differing question is a lost one with chance
(differ rate + loss) / (2 * differ rate). The power is the chance that the two-sided sign test
lands below the level with more lost than gained questions. Everything uses only the standard
library and is exact apart from float rounding. The rounding comes mostly from the logarithm of
the largest binomial term and stays below 1e-9 up to MOST_QUESTIONS.

Questions that share a database and fail together are worth fewer independent questions. An
optional design effect scales the run down to floor(n / design effect) before the sum, which
raises the sample size that reaches a target. The default design effect is 1, so the plan stays
the independent one. `cluster_design_effect` is that factor when a whole cluster fails together.
"""

import functools
import math
from collections.abc import Iterator
from fractions import Fraction

# The usual defaults: the sign test must land below 0.05, as in release-gate, and a plan should
# see the loss four times in five.
LEVEL = 0.05
POWER = 0.8
EXACT_SCAN_LIMIT = 500

# A walk over binomial chances stops once everything it leaves out is certain to add up to less
# than this.
NEGLIGIBLE = 1e-18

# Plans go up to this many questions. That keeps every plan within seconds, and the search for a
# loss too small to see ends here.
MOST_QUESTIONS = 100_000

# Bisection on the loss stops when the interval is this narrow: 0.0001 points, far finer than
# the one decimal a loss is reported with.
LOSS_RESOLUTION = 1e-6


def sign_test(lost: int, gained: int) -> float:
    """Return the p-value of the exact two-sided sign test on `lost` and `gained` questions.

    The same test as in release-gate and sql-under-compression: if both versions were equally
    good, each differing question would be a fair coin toss, and the p-value is the chance that
    fair tosses split at least as unevenly. For right-or-wrong answers it is the exact McNemar test.
    """
    if lost < 0 or gained < 0:
        raise ValueError(f"cannot test {lost} lost and {gained} gained questions")
    tosses = lost + gained
    if tosses == 0:
        return 1.0
    one_side = sum(math.comb(tosses, heads) for heads in range(min(lost, gained) + 1))
    splits: int = 2**tosses
    # Python divides big integers exactly and rounds once, so this stays accurate for large counts.
    return min(1.0, 2 * one_side / splits)


def lost_needed(differing: int, level: float) -> int | None:
    """Return the fewest lost questions out of `differing` that put the sign test below `level`.

    For 85 differing questions at 0.05 this is 53: 53 lost to 32 gained is below 0.05, 52 to 33
    is not. None means that no split of this many questions gets below the level.
    """
    if differing < 0:
        raise ValueError(f"cannot split {differing} questions")
    _check_level(level)
    return _counts_for(level).lost_needed(differing)


def power(
    questions: int,
    differ_rate: float,
    loss: float,
    level: float = LEVEL,
    *,
    design_effect: float = 1.0,
) -> float:
    """Return the chance that a run of `questions` shows the loss with the sign test below `level`.

    A design effect above 1 uses floor(questions / design effect) independent questions, the most a
    clustered run is worth when its variance is that many times larger. Fewer than one independent
    question has chance 0. The default of 1 is the independent plan.
    """
    _check_questions(questions)
    _check_design_effect(design_effect)
    plan = _Plan(differ_rate, loss, level)
    questions = _independent_questions(questions, design_effect)
    if questions < 1:
        return 0.0
    return plan.power(questions)


def questions_needed(
    differ_rate: float,
    loss: float,
    level: float = LEVEL,
    target: float = POWER,
    *,
    design_effect: float = 1.0,
) -> int | None:
    """Return the number of questions at which the power reaches `target` and one fewer does not.

    None means that MOST_QUESTIONS are not enough. The search doubles the size until the power
    reaches the target, then bisects. That finds the fewest questions when the power grows with
    the number of questions, which it did in every check with fewer than 80 % of the questions
    differing. From 80 % on, the differing count is almost fixed, the power can drop a little from
    one size to the next, and a smaller run may reach the target as well.

    A design effect above 1 measures that power at floor(n / design effect) questions, so the size
    that reaches the target is larger. The default of 1 is the independent plan.
    `cluster_design_effect` supplies the design effect when that many questions fail together.
    """
    _check_target(target)
    _check_design_effect(design_effect)
    plan = _Plan(differ_rate, loss, level)
    max_independent = _independent_questions(MOST_QUESTIONS, design_effect)
    if max_independent < 1:
        return None
    too_few, enough = 0, 1
    while plan.power(enough) < target:
        if enough == max_independent:
            candidate = _plateau_candidate(plan, max_independent, target)
            if candidate is None:
                return None
            if max_independent <= EXACT_SCAN_LIMIT:
                return _questions_for_independent(candidate, design_effect)
            too_few, enough = min(too_few, candidate - 1), candidate
            break
        too_few, enough = enough, min(2 * enough, max_independent)
    while enough - too_few > 1:
        middle = (too_few + enough) // 2
        if plan.power(middle) >= target:
            enough = middle
        else:
            too_few = middle
    return _questions_for_independent(enough, design_effect)


def detectable_loss(
    questions: int,
    differ_rate: float,
    level: float = LEVEL,
    target: float = POWER,
    *,
    design_effect: float = 1.0,
) -> float | None:
    """Return the smallest loss that a run of `questions` shows with chance `target`.

    None means that even losing every differing question is not enough. 0 means that no loss is
    needed, which happens only for a target at or below half the level. The power grows with the
    loss, so bisection finds everything in between.

    A design effect above 1 answers for floor(questions / design effect) independent questions, so
    the smallest loss is larger. The default of 1 is the independent run. Fewer than one
    independent question returns None.
    """
    _check_questions(questions)
    _check_target(target)
    _check_design_effect(design_effect)
    questions = _independent_questions(questions, design_effect)
    if questions < 1:
        _check_rate(differ_rate)
        _check_level(level)
        return None
    if _Plan(differ_rate, differ_rate, level).power(questions) < target:
        return None
    if _Plan(differ_rate, 0.0, level).power(questions) >= target:
        return 0.0
    too_small, enough = 0.0, differ_rate
    while enough - too_small > LOSS_RESOLUTION:
        middle = (too_small + enough) / 2
        if _Plan(differ_rate, middle, level).power(questions) >= target:
            enough = middle
        else:
            too_small = middle
    return enough


def cluster_design_effect(cluster_size: int) -> float:
    """Return the design effect when `cluster_size` questions share a database and fail together.

    Kish's design effect is 1 + (cluster size - 1) times the correlation inside the cluster.
    Failing together is a correlation of 1, so the design effect equals the cluster size and each
    database counts as one independent question. A weaker dependence is a design effect between 1
    and this number; pass that number to `power`, `questions_needed` and `detectable_loss`.
    """
    if cluster_size < 1:
        raise ValueError(f"a database cluster must hold at least 1 question, not {cluster_size}")
    return float(cluster_size)


class _Plan:
    """One differ rate, loss and level; remembers the chance of a shown loss per differing count."""

    def __init__(self, differ_rate: float, loss: float, level: float) -> None:
        _check_rate(differ_rate)
        if not 0 <= loss <= differ_rate:
            raise ValueError(
                f"the loss must be between 0 and the differ rate {differ_rate}, not {loss}: "
                "a run cannot lose more questions than differ"
            )
        _check_level(level)
        self.differ_rate = differ_rate
        self.counts = _counts_for(level)
        self.lost_share = (differ_rate + loss) / (2 * differ_rate)
        self._shown: dict[int, float] = {}

    def power(self, questions: int) -> float:
        return math.fsum(
            chance * self._shows_loss(differing) for differing, chance in _binomial(questions, self.differ_rate)
        )

    def _shows_loss(self, differing: int) -> float:
        if differing not in self._shown:
            needed = self.counts.lost_needed(differing)
            self._shown[differing] = 0.0 if needed is None else _at_least(needed, differing, self.lost_share)
        return self._shown[differing]


class _LostNeeded:
    """`lost_needed` for one level and every differing count up to the largest asked for.

    The counts are built one differing count d at a time, with exact integers. The state is the
    next gained count g to check, the number of splits with fewer than g gained (all of them below
    the level) and C(d, g), the number of splits with exactly g gained. Pascal's rule,
    C(d + 1, j) = C(d, j) + C(d, j - 1), carries the state from d to d + 1. A split below the level
    stays below it with one more differing question, because the same number of gained questions
    is then rarer, so g never moves back.
    """

    def __init__(self, level: float) -> None:
        self.level = level
        self._needed: list[int | None] = [None]
        self._gained = 0
        self._below = 0
        self._ways = 1

    def lost_needed(self, differing: int) -> int | None:
        while len(self._needed) <= differing:
            self._add_one()
        return self._needed[differing]

    def _add_one(self) -> None:
        differing, gained = len(self._needed) - 1, self._gained
        one_fewer = self._ways * gained // (differing - gained + 1)  # C(differing, gained - 1)
        self._below = 2 * self._below - one_fewer
        self._ways += one_fewer
        differing += 1
        splits: int = 2**differing
        while 2 * (self._below + self._ways) / splits < self.level:
            self._below += self._ways
            self._ways = self._ways * (differing - gained) // (gained + 1)
            gained += 1
        self._gained = gained
        self._needed.append(differing - gained + 1 if gained > 0 else None)


@functools.cache
def _counts_for(level: float) -> _LostNeeded:
    return _LostNeeded(level)


def _independent_questions(questions: int, design_effect: float) -> int:
    """Return the independent questions a run is worth.

    A design effect of 1 leaves the run unchanged. Above 1, only the whole questions in
    n / design effect count, computed from the exact decimal representation of `design_effect`
    so binary float rounding (such as 110 / 1.1) does not drop a whole question.
    """
    if design_effect == 1.0:
        return questions
    return int(questions // Fraction(str(design_effect)))


def _questions_for_independent(independent: int, design_effect: float) -> int:
    """Return the fewest raw questions worth at least `independent` independent questions."""
    if design_effect == 1.0:
        return independent
    return math.ceil(independent * Fraction(str(design_effect)))


def _plateau_candidate(plan: _Plan, max_independent: int, target: float) -> int | None:
    """Search back over sawtooth peaks when the cap lands in a non-monotonic dip."""
    if max_independent <= EXACT_SCAN_LIMIT:
        return next((n for n in range(1, max_independent) if plan.power(n) >= target), None)
    needed = plan.counts.lost_needed(max_independent)
    if needed is None:
        return None
    gained = max_independent - needed
    for candidate in range(max_independent - 1, 0, -1):
        cand_needed = plan.counts.lost_needed(candidate)
        if cand_needed is None or candidate - cand_needed < gained - 2:
            break
        if plan.power(candidate) >= target:
            return candidate
    return None


def _check_questions(questions: int) -> None:
    if not 1 <= questions <= MOST_QUESTIONS:
        raise ValueError(f"a run must have between 1 and {MOST_QUESTIONS:,} questions, not {questions:,}")


def _check_rate(differ_rate: float) -> None:
    if not 0 < differ_rate <= 1:
        raise ValueError(f"the differ rate must be above 0 and at most 1, not {differ_rate}")


def _check_level(level: float) -> None:
    if not 0 < level < 1:
        raise ValueError(f"the level must be above 0 and below 1, not {level}")


def _check_design_effect(design_effect: float) -> None:
    if not math.isfinite(design_effect) or design_effect < 1:
        raise ValueError(f"the design effect must be at least 1, not {design_effect}")


def _check_target(target: float) -> None:
    if not 0 < target < 1:
        raise ValueError(f"the wanted power must be above 0 and below 1, not {target}")


def _terms(n: int, p: float, start: int, step: int) -> Iterator[tuple[int, float]]:
    """Yield (k, chance of exactly k) for k = start, start + step, ... while the chances shrink.

    The walk has to start where the chances only shrink in its direction, which holds from the
    most likely k outwards. The ratio of neighbouring chances then only falls further out, so
    everything after a chance c with next ratio r adds up to less than c * r / (1 - r). The walk
    stops at the end of the range or once that bound is below NEGLIGIBLE.
    """
    if not 0 <= start <= n:
        return
    log_ways = math.lgamma(n + 1) - math.lgamma(start + 1) - math.lgamma(n - start + 1)
    k, chance = start, math.exp(log_ways + start * math.log(p) + (n - start) * math.log1p(-p))
    odds = p / (1 - p)
    while True:
        yield k, chance
        if not 0 <= k + step <= n:
            return
        ratio = (n - k) / (k + 1) * odds if step == 1 else k / (n - k + 1) / odds
        # Next to the peak, rounding can make the ratio exactly 1; the walk then simply goes on.
        if ratio < 1 and chance * ratio / (1 - ratio) < NEGLIGIBLE:
            return
        k, chance = k + step, chance * ratio


def _binomial(n: int, p: float) -> Iterator[tuple[int, float]]:
    """Yield (k, chance of exactly k) of the binomial distribution, leaving out negligible terms."""
    if p == 1:
        yield n, 1.0
        return
    mode = math.floor((n + 1) * p)
    yield from _terms(n, p, mode, 1)
    yield from _terms(n, p, mode - 1, -1)


def _at_least(smallest: int, n: int, p: float) -> float:
    """Return the chance of at least `smallest` of `n` for a binomial share `p`.

    It sums the side whose chances shrink from the first one on: the upper tail directly when
    `smallest` is at or above the most likely value, otherwise one minus the lower tail. A first
    chance too small for a float then means the whole sum is negligible.
    """
    if p == 1:
        return 1.0
    if smallest >= math.floor((n + 1) * p):
        return math.fsum(chance for _, chance in _terms(n, p, smallest, 1))
    return 1.0 - math.fsum(chance for _, chance in _terms(n, p, smallest - 1, -1))
