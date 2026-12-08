# how-many-questions

[![PyPI](https://img.shields.io/pypi/v/how-many-questions.svg)](https://pypi.org/project/how-many-questions/)
[![Python 3.12+](https://img.shields.io/pypi/pyversions/how-many-questions.svg)](https://pypi.org/project/how-many-questions/)
[![ci](https://github.com/zuhalsicim/how-many-questions/actions/workflows/ci.yml/badge.svg)](https://github.com/zuhalsicim/how-many-questions/actions/workflows/ci.yml)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24711636.svg)](https://doi.org/10.5281/zenodo.24711636)

**PyPI:** [pypi.org/project/how-many-questions](https://pypi.org/project/how-many-questions/) · **Project page & proof:** [zuhalsicimkaradavut.com/projects/how-many-questions](https://zuhalsicimkaradavut.com/projects/how-many-questions/) · **Paired benchmark:** [sql-under-compression](https://github.com/zuhalsicim/sql-under-compression) · **Author:** [Zuhal Karadavut (Zuhal Sicim · @zuhalsicim)](https://zuhalsicimkaradavut.com)

```bash
pip install how-many-questions
how-many-questions --from 59 26 1034 --questions 200
```

How many questions does an eval need before it can see that a new version of a model, a 4-bit copy
for example, answers worse than the old one?

It depends on two numbers: the loss to be found, and the share of questions the two versions answer
differently. With 85 of 1,034 questions answered differently (8.2 %) and a loss of 3.2 points, a
run needs 668 questions to see the loss with a chance of 80 %. A run of 200 questions sees it with
a chance of 26.9 %.

These are the numbers of a real comparison. In
[sql-under-compression](https://github.com/zuhalsicim/sql-under-compression), Qwen2.5-Coder-1.5B-Instruct
at q4_k_m answered 85 of the 1,034 Spider questions differently from f16 and lost 3.2 points: 59
questions lost, 26 gained, p = 0.00045 in the exact sign test. My first run there had 200 questions
and could not see the loss (9 lost, 5 gained, p = 0.424). Taking the full run's numbers as the truth,
that was the likely outcome, not bad luck.

## Use

Python 3.12 or newer, nothing to install: clone the repository and run it from its folder.

How many questions a loss needs, and the chance of a run of a given size. `--from` takes the counts
of a finished run, questions lost, questions gained and questions asked, so nothing is rounded. Without
`--loss`, it plans for the measured loss of that same run and prints a warning note:

```
$ python -m howmany --from 59 26 1034 --questions 200
Questions needed: 668
  for a chance of 80.0 % to see a loss of 3.2 points (33 of 1,034 questions)
  (sign test below 0.05, 85 of 1,034 questions answered differently).
At 200 questions the chance is 26.9 %.
Note: this plans for the measured loss of the same run, which tends to understate the sample size needed; pass --loss with the smallest loss that would matter.
```

To keep the unrounded differ rate from a finished run while planning for a smaller loss that would
matter, pair `--from` with `--loss`:

```
$ python -m howmany --from 59 26 1034 --loss 2.6 --questions 200
Questions needed: 1,010
  for a chance of 80.0 % to see a loss of 2.6 points
  (sign test below 0.05, 85 of 1,034 questions answered differently).
At 200 questions the chance is 17.9 %.
```

Before a run there are no counts yet, so `--differ` and `--loss` take a share in percent and a loss
in points. Rounded to one decimal, the same run gives a slightly different plan:

```
$ python -m howmany --differ 8.2 --loss 3.2 --questions 200
Questions needed: 663
  for a chance of 80.0 % to see a loss of 3.2 points
  (sign test below 0.05, 8.2 % of questions answered differently).
At 200 questions the chance is 27.1 %.
```

The smallest loss a run of a given size sees with a chance of 80 %:

```
$ python -m howmany --differ 8.2 --questions 200
Smallest loss seen with a chance of 80.0 % at 200 questions: 5.8 points
  (sign test below 0.05, 8.2 % of questions answered differently).
```

```
$ python -m howmany --differ 8.2 --questions 1034
Smallest loss seen with a chance of 80.0 % at 1,034 questions: 2.6 points
  (sign test below 0.05, 8.2 % of questions answered differently).
```

The share of differing questions comes from a pilot run: count the questions the two versions
answer differently and divide by the questions asked. In the first run above that was 14 of 200,
7 %:

```
$ python -m howmany --differ 7 --loss 3.2
Questions needed: 571
  for a chance of 80.0 % to see a loss of 3.2 points
  (sign test below 0.05, 7 % of questions answered differently).
```

`--level` sets the level the sign test must land below (default 0.05), `--power` the wanted chance
(default 0.8). The same functions are in `howmany/power.py`: `power`, `questions_needed`,
`detectable_loss`, `sign_test` and `lost_needed`. `cluster_design_effect` turns a database cluster
size into a design effect.

Questions that share a database tend to fail together, so the independent plan is too small for
them. `--cluster-size` is how many questions share one database and fail together. That size is
the design effect: twenty questions that fail together count as one, and the plan grows from 668
to 13,360. `--design-effect` sets the multiplier when the dependence is weaker. Leaving both off
keeps the independent plan, 668 questions and a chance of 26.9 % at 200.

```
$ python -m howmany --from 59 26 1034 --cluster-size 20
Questions needed: 13,360
  for a chance of 80.0 % to see a loss of 3.2 points (33 of 1,034 questions)
  (sign test below 0.05, 85 of 1,034 questions answered differently, cluster size 20).
Note: this plans for the measured loss of the same run, which tends to understate the sample size needed; pass --loss with the smallest loss that would matter.
```

```
$ python -m howmany --from 59 26 1034 --design-effect 2 --questions 200
Questions needed: 1,336
  for a chance of 80.0 % to see a loss of 3.2 points (33 of 1,034 questions)
  (sign test below 0.05, 85 of 1,034 questions answered differently, design effect 2).
At 200 questions the chance is 10.6 %.
Note: this plans for the measured loss of the same run, which tends to understate the sample size needed; pass --loss with the smallest loss that would matter.
```

## How it works

Both versions answer the same questions, so only the questions they answer differently tell them
apart. "Lost" went from right to wrong, "gained" from wrong to right. The exact sign test asks how
likely a split at least this uneven would be if each differing question were a fair coin toss. It
is the test that [release-gate](https://github.com/zuhalsicim/release-gate), my tool for deciding whether a model version may replace the current
release, and sql-under-compression use; for right-or-wrong answers it is the exact McNemar test.

For a plan, the number of differing questions in a run of n is binomial with n and the differ rate,
and each differing question is lost with chance (differ rate + loss) / (2 x differ rate). The power
is the chance that the test lands below the level with more lost than gained questions. The code
sums it over every number of differing questions, leaving out only terms that add up to less
than 1e-18; for each number, the fewest lost questions that reach the level are counted with
exact integers. The search for a sample size
doubles the run until the power reaches the target, then bisects.

A design effect above 1, or a cluster size that sets one, runs that sum at the greatest whole
number of questions not above n / design effect. The search then returns a larger count. The
default design effect is 1, which uses n itself, so 668 and 26.9 % stay put.

The tests check the power against a sum over every possible outcome for runs of up to 47 questions
(within 1e-12), the counts against a direct scan with the sign test, the thresholds and p-values
against the ones sql-under-compression publishes, and the power against the table in
[my article on that run](https://huggingface.co/blog/ZuhalSicim/4-bit-loss-200-questions-could-not-see).
Every example in this README is a test:
it is run and its output compared with the lines shown here.

## Limits

- **The two inputs are assumptions.** Using the loss that a run has just measured to explain that
  same run's p-value is circular. Plan with the smallest loss that would matter, for example the
  largest one a release may lose, by passing `--loss` (alone with `--differ`, or alongside `--from`).
- **The differ rate of a pilot is itself uncertain.** A higher differ rate needs more questions for
  the same loss, so the safe choice is the upper end of the pilot's interval.
- **The default plan takes questions as independent.** Spider's questions share 20 databases, and
  questions on the same database tend to fail together. Then the real noise is larger than the
  sign test assumes, and the independent plan, 668 questions and 26.9 % at 200, is too small.
  `--cluster-size` or `--design-effect` raises that count: the power at n questions is the
  independent power at floor(n / design effect), and a cluster size is the design effect when
  those questions fail together. That is Kish's design effect, the variance ratio in Evan Miller's
  [Adding Error Bars to Evals](https://arxiv.org/abs/2411.00640). A clustered sign test would need
  each database's own lost and gained counts, which a plan does not have, so the adjustment is
  this effective number of questions.
- **Only a loss counts.** The test is two-sided, as in release-gate, but the power counts only the
  runs that show more lost than gained questions.
- **From 80 % of questions differing, the power can drop a little with one more question.** Then
  the number of differing questions is almost fixed. The size found reaches the target and one
  question fewer does not, but a smaller run may reach it too: with 95 % of questions differing and
  a loss of 73 points it reports 15, while 13 already reaches 80 %. Below 80 % no such case was
  found.
- **Runs go up to 100,000 questions.** A plan that needs more is reported as "more than 100,000".
  The slowest plan measured took 14 s.
- The smallest loss is printed rounded up to one decimal, so the printed loss is seen with at
  least the wanted chance.

## Run the checks

```
pip install -r requirements-dev.txt
ruff check . && ruff format --check .
mypy
vulture howmany tests --min-confidence 80
pytest
```

The reasons behind each choice are in [DECISIONS.md](DECISIONS.md).

## Files

- `howmany/power.py`: the sign test, its power, the sample size, the smallest loss, and a cluster adjustment
- `howmany/__main__.py`: the command line (`--differ` and `--loss`, or `--from`, plus `--design-effect` or `--cluster-size`)
- `tests/`: the checks above
- `CITATION.cff`: how to cite the tool ("Cite this repository" on GitHub; Zenodo reads it for a DOI)

## Current focus

My recent work focuses on numerical reliability for scientific machine learning ([`sciml-precision-audit`](https://github.com/zuhalsicim/sciml-precision-audit)) and formal SQL verification in Lean 4 ([`sql-rewrite-scorecard`](https://github.com/zuhalsicim/sql-rewrite-scorecard)). Full write-ups are at [zuhalsicimkaradavut.com](https://zuhalsicimkaradavut.com).
