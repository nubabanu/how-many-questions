# Decisions

Each entry: what was chosen, why, and what was rejected.

## The question

### Plan before a run; release-gate decides after it

release-gate takes the results of a finished run and says ship, hold or cannot tell. This tool
answers the question before the run: how many questions it needs, or how small a loss a run of a
given size can show. Both use the same exact sign test, so a plan here and a decision there speak
the same language. Rejected: a planning page inside release-gate, which would tie a small,
dependency-free calculation to a web app with a backend.

### The inputs: the differ rate and the loss

The noise of a paired comparison comes only from the questions the two versions answer
differently, so their share is what a plan needs, together with the loss to be found. Two
accuracies do not fix it: 60 % against 57 % can come from 3 % of questions differing or from 30 %,
and for 80 % power the first needs 263 questions, the second 2,677. A pilot run measures the differ rate directly. Rejected:
two accuracies plus a correlation, which nobody has at hand before a run.

### Exact, not the normal approximation

The normal approximation for paired proportions, n = ((z(0.975) + z(0.8)) x sigma / loss)^2 with
sigma^2 = differ rate - loss^2, gives 626 questions for the first README example (85 of 1,034
questions differing, a loss of 33 of them); the exact computation gives 668, 7 % more. With few differing questions,
the regime a plan for a small eval is in, the approximation is too hopeful. The exact sum takes
milliseconds for realistic plans. Rejected: the approximation, and simulation, which would make
every answer carry its own noise.

### The test of release-gate: two-sided, below the level

`sign_test` is copied from release-gate (`release_gate/stats.py`) and sql-under-compression, and
a split counts when its p-value is below the level, not at it, as in release-gate's "hold". The
tests check it against the p-values and thresholds sql-under-compression publishes. Rejected:
importing release-gate, which would pull in its web dependencies for one function.

### Only a shown loss counts toward the power

The power is the chance that the test lands below the level with more lost than gained questions.
A run that shows a gain is not one that found the loss. With no loss the power therefore stays
below half the level, and a test checks that. Rejected: counting rejections on both sides, which
would report power for finding something other than what was asked.

## The computation

### Walk the binomial from its peak and stop when the rest is negligible

The number of differing questions is binomial. The code starts at its most likely value and walks
outwards, each step multiplying by the ratio r of neighbouring terms. That ratio only falls further
out, so everything after a term c adds up to less than c x r / (1 - r), and the walk stops once
that bound is below 1e-18 (`NEGLIGIBLE`). The first version stopped only when a term was below
1e-18 and the next less than half of it; the review found that this walked 33,335 terms at 100,000
questions and a differ rate of 50 %, where 2,771 suffice, and a plan took 60 s instead of 1.3 s.
Rejected: summing all n + 1 terms, which is slower still for no gain in accuracy.

### Rounding: below 1e-9 up to 100,000 questions

The largest term comes from logarithms of factorials, and for 100,000 questions those are about a
million while the result is between -3 and -6, so the subtraction loses digits. Measured over
differ rates from 0.001 to 0.999, the terms of a 100,000-question run add up to 1 within 3.2e-10. A power is
reported with one decimal in percent. Rejected: exact integer arithmetic throughout, which would be
far slower for nothing a user can see.

### The fewest lost questions, with exact integers and Pascal's rule

For each number of differing questions d, the plan needs the fewest lost questions that put the
sign test below the level. Recomputing that sum for every d costs time that grows with d squared.
Instead, `_LostNeeded` carries the sums from d to d + 1 with Pascal's rule,
C(d + 1, j) = C(d, j) + C(d, j - 1), in exact integers. A split below the level stays below it
with one more differing question, so the count never moves back. A test compares the result with
a direct scan with `sign_test` for every d below 300 at five levels. Rejected: float tails for the
critical count, which can be off by one exactly where the p-value is close to the level.

### Sample size: doubling, then bisection

The power grew with the number of questions in every check with fewer than 80 % of the questions
differing, so doubling until the target is reached and then bisecting finds the fewest questions
in about 20 power evaluations. From 80 % on, the number of differing questions is almost fixed and
the power can drop a little from one size to the next: the review counted 196 such drops on a grid
of differ rates from 5 to 95 %, all at 80 % or more. With 95 % differing and a loss of 73 points the
search reports 15 while 13 already reaches 80 %. The result always reaches the target while one
question fewer does not, and the README states the limit. A test pins two such cases. Rejected: a
linear scan, which is 10 times slower for a 1-point loss at an 11 % differ rate (2.6 s against
0.26 s to reach 8,813 questions), and a fix that only matters for comparisons where nearly every
answer changes.

### Stop at 100,000 questions

`MOST_QUESTIONS`, for the search and for `--questions` alike. A loss too small to see would
otherwise send the search on for minutes. Measured on my laptop: "more than 100,000" comes back
in 0.4 s at a differ rate of 8.2 %, 5 s at 50 % and 9 s at 100 %; the slowest plan, the smallest
loss for 100,000 questions at 50 %, takes 14 s. Rejected: no limit, with which the review's
plans for a million questions did not finish in four minutes.

### Bisection on the loss to 1e-6

`LOSS_RESOLUTION`: 0.0001 points, far finer than the one decimal the command line prints. The
power grows with the loss, so bisection is safe. A test checks that the power reaches the target at
the result and not one resolution step below it. When even no loss reaches the target, which only
a target at or below half the level allows, the answer is 0 rather than the first bisection step.

### Clustered questions: an optional design effect

Spider's questions share about 20 databases, and questions on one database fail together, so the
variance of a paired difference is larger than an independent sign test assumes. The independent
plan is then too small. `design_effect` on `power`, `questions_needed` and `detectable_loss` runs
the same exact sum at floor(n / design effect) questions, and the search returns a larger n.
`cluster_design_effect(m)` is Kish's design effect when m questions fail together: the correlation
inside the cluster is 1, so the design effect equals m. The command line takes `--design-effect`
or `--cluster-size`. Neither is on unless asked.

The default stays 1 so the published plan stays the independent one: 668 questions, and 26.9 % at
200 questions, for 59 lost, 26 gained and 1,034 asked. A design effect below 1 is refused, because
it would shrink that plan. Flooring keeps the exact sum and treats the clustered run as no more
informative than the independent run of that size. Miller's sample-size formula plugs the clustered
variance into the same plan; the ratio of the variances is this design effect.

Rejected: turning the adjustment on by default, which would replace 668 and 26.9 %; a clustered
sign test, which needs each database's lost and gained counts, and a plan does not have them; an
intra-cluster correlation flag, because a measured dependence is already a design effect between 1
and the cluster size.

### Defaults: level 0.05, power 80 %

`LEVEL` and `POWER`. 0.05 is release-gate's level, so a plan and a later decision use the same
test. 80 % is the usual target in sample size planning; `--power 0.9` is one flag away.

## The tool

### Standard library only, run from a clone

No dependency at run time, so `python -m howmany` works with any Python from 3.12 on. CI tests
3.12; the command line also ran with 3.13 on my laptop. Like the other repositories it has no build backend; the functions are in
one module to copy or import. Rejected: numpy or scipy (a heavy install for sums of a few hundred
terms) and a package on PyPI before anyone has asked for one.

### Percent and points on the command line

People talk about accuracies in percent and losses in points, so the command line takes and prints
those; the functions take parts of one, as the formulas do. Impossible plans (a loss larger than
the differ rate, a level of 1) end with a usage error in the units typed, before any computing.
The smallest loss is rounded up: at 800 questions and 8.2 % differing it is 2.912 points, and
rounding to 2.9 would print a loss that is seen with a chance below 80 %.

### Counts from a run: `--from`

A finished run ends with counts: questions lost, questions gained, questions asked. Typed as
percent and points with one decimal, the counts of sql-under-compression (59, 26, 1,034) become
8.2 % and 3.2 points, and the plan moves from 668 questions and 26.9 % at 200 questions to 663 and
27.1 %. The first published README showed the rounded plan, while my article on the same run gives
27 % from the counts. `--from LOST GAINED QUESTIONS` sets both inputs from the counts, and the plan
names them as counts. It cannot be combined with `--differ` or `--loss`, so a plan has one source.
Rejected: more decimals for `--differ` and `--loss` (8.22 and 3.19 still give 669 questions), and a
fraction syntax such as `--differ 85/1034`, which would need its own parser.

### Development tools pinned, no lockfile

`requirements-dev.txt` pins ruff, mypy, vulture, import-linter and pytest to the versions my other repositories
use, and CI runs exactly these (plus `dependency-review-action` on pull requests and weekly grouped Dependabot updates). With no dependency at run time there is nothing for a lockfile or
pip-audit to protect for a user (`howmany/py.typed` marks the package for downstream type checkers, and `import-linter` keeps `howmany.power` free of CLI imports). Coverage is not measured; the tests are chosen by what they prove
(every outcome summed, every count scanned, every published number), not by lines reached.
Rejected: uv and a lockfile for five development tools.

### The README examples are tests

`tests/test_cli.py` runs every example in the README and compares the printed lines. A changed
number cannot go unnoticed in the README.

### CITATION.cff

The citation record is a `CITATION.cff` at the top level: GitHub turns it into "Cite this
repository", and Zenodo reads it when it archives a release and gives it a DOI, so the author,
ORCID and summary are written once. It names no version or date; the release tag carries those.
Rejected: a `.zenodo.json` next to it, which would hold the same record twice.
