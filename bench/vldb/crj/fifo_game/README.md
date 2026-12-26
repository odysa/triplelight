# FIFO proof games and terminal decisions

A common-goal path filter can retire a demand before the opposite search
ever reaches that root. The distinction matters when deciding which half
of a paid tie to try first. This package checks when a single event can
finish **all remaining demands**, including later rows that need no new
deliveries. It changes no executor or default.

Two quantities matter. B counts demanded roots the opposite traversal
has never reached, including previously retired roots. H counts those
still needing a proof. With H≥2 a single selected delivery can finish
everything only by ending a negative search and publishing its closure.
This gives a stable choice with at most one extra end-of-posting bit per
fresh tie. Under the specified price it never loses to the reference
orientation coin on the same graph and draw. A more aggressive rule
for B≥2 has unavoidable losses on other inputs.

## Reproduce

Use Python 3.10 or later and the standard library. From the repository root
or unpacked candidate, run

```sh
python3 -IB bench/vldb/crj/fifo_game/check.py
python3 -IB bench/vldb/crj/fifo_game/check.py --full
```

The first command is the CI smoke check. Both commands verify
[expected.json](expected.json) and exit nonzero on mismatched prices,
traces, unit tests or aggregate counts. No live dataset, engine, network
or additional package is needed. The full command enumerates both panels.
From inside this directory the equivalent entry point is `python3 -IB check.py`.

An optional check compares the independent ledger with the repository's
existing Python curve, brute-force cutoff oracle and control policy models.
Set `CHECKOUT` to a trusted source tree matching [sources.sha256](sources.sha256).

```sh
python3 -IB bench/vldb/crj/fifo_game/check.py --checkout "$CHECKOUT"
```

This checks the reviewed source hashes and import origins before comparison.
Missing or changed source files fail the optional check. The pinned run covers
408 original requests and 192 additional challenges. No Rust binary runs.

## Finite checks

The full terminal panel has 111,616 graph, demand, proof and price
configurations. Five policies are run on both coin realizations, giving
1,116,160 executions. These synthetic configurations are deliberately
enumerated, with repeated use of the same graphs. The columns below count
configurations. A saving is certain when both draws strictly improve
the strict schedule on a configuration attaining 2 OPT. The two right
columns compare expected bills with the terminal coin over **all** cases.
Each change in expectation is exactly K/2, where K=p+q.

| Policy | Certain saving among 72,775 equalities | Lower bill than coin | Higher bill than coin |
| --- | ---: | ---: | ---: |
| Coin on fresh ties | 19,561 | 0 | 0 |
| Opposite queue only | 23,317 | 15,284 | 2,212 |
| Opposite end bit | 44,439 | 37,720 | 5,102 |
| Selected closure test | 35,409 | 17,276 | 0 |
| Hybrid | 44,439 | 39,148 | 3,674 |

* Three labels cover every directed graph including loops, every nonempty
  ordered subset of distinct roots, goal 3, direct and meeting evidence,
  and prices (1,1), (1,4), (2,1). This gives 46,080 configurations.
* Four labels cover every directed graph including loops with roots (1,2),
  goal 4, meetings and prices (1,1), giving 65,536 configurations.
* At the critical tie, 19,552 cases had B≥2, including 16,168 with H≥2.
  In 672 of the latter, selected negative closure alone could finish.
  Across both draws of the closure rule there were 5,056 selected END
  hints. These are counted but carry no charge in the work objective.

The full verifier also checks 19 unit tests, two series of 768 repeated-work
examples, 53 dense stopping families with 1,018 graphs including reference
transcripts, 1,272,915 dense grid states, 36 small posterior trees and 1,284
auxiliary rank games. These are logical delivery costs. They do not estimate
the frequency of ties, memory traffic or elapsed time in WDBench.

## Boundaries and implementation

* [Work and evidence](MODEL.md) specifies the single-plan cutoff oracle.
  Committed ties admit finite all-positive inputs costing exactly twice OPT
  on every draw, even with many discounted events.
* [Terminal waiver](TERMINAL.md) proves an expected additive improvement of
  gcd(p,q) for positive OPT under a restricted whole-batch stopping rule.
  [Retired arrivals](ARRIVALS.md) proves the conditional rules and gives
  indistinguishable inputs, a stale-counter failure and a stability limit.
* [Finite stopping game](GAME.md) allows arbitrary adaptive single-cell FIFO
  progress. It gives exact rational minimax values on a promised family.
  The worst-case supremum remains two across unbounded finite graph sizes.
* [Source audit and prior work](ENGINE.md) identifies the checked scheduler,
  stronger storage primitives and metadata that invalidate broader claims.

`terminal.py` prices cuts and checks prefix inclusions, waiver tokens and
the equality cases. `visible.py` makes decisions from the paid transcript
and its specified hint permission. `obligations.py` compares them at each
tie and checks every original-row verdict by an independent fixed point.
`game.py` supplies lower priors and matching schedules. `verify.py` checks
the schedules, single-step grid and raw-observation trees independently.
The checker covers finite instances. The general statements additionally
depend on the mathematical arguments and their stated assumptions.
