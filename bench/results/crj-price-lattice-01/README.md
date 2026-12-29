# How many equal slots does an optimal reachability lottery need?

A reachability scheduler can draw a plan uniformly from a table that
contains repetitions. How small can that table be without worsening the
best guarantee against an unknown price for repeated posting reads?
This is a question about the [finite price game](../crj-price-game-01/GAME.md).
It measures logical work with the traversal transcripts known.
It does not predict a speedup, an online ratio or a RAM requirement.

The hardest arithmetic case in the archive illustrates the distinction.
The recorded optimum for the meeting game on query 143 uses **three
distinct plans**. Every optimal uniform table needs at least **60,679,682,819 equiprobable slots**.
Three cumulative endpoints fit in 24 bytes as integers of 64 bits each.
This represents the probabilities. It excludes the plans themselves,
the random source and the selection code.

## From one minimum cut to all paid changes

1. An optimal price exposes a family of minimum cuts. Every plan assigned
   positive probability by an optimal lottery must minimize that price.
   Every positively weighted cap must attain its target in expectation.
2. The family is closed under union and intersection. Each cap is
   submodular. The weighted sum has no slack at a minimum, so every
   positively weighted cap is modular on the family.
3. Contract the residual graph and follow a single maximal chain of
   minimum cuts. Record the changes on the paid caps. Their integer span
   describes the lattice of all changes relative to the first cut.
4. A table of size D must reach D times the target displacement in this
   lattice. This gives a divisibility lower bound. A separately verified
   optimal mixture whose probabilities have a common denominator D
   supplies the upper bound.

The [chain argument](proof/README.md) uses the classical residual
description of all minimum cuts. [Antecedents and checks](proof/CHECKS.md)
identify the ingredients and the limits of the evidence. The
[unpaid-cap examples](proof/WITNESS.md) show where the argument fails.

## Where the lower bound closes

On the [twenty archived game projections](raw/slots.json), the lattice
calculation agrees with the denominator of a feasible witness in every
case. Ten improve on the bound from requiring integral totals alone.
There are nine distinct demand hashes and 18 distinct combinations of
model and transcript. Queries 125 and 132 repeat a record within each
model. [An independent check](audit/ARITHMETIC.md) also recovers the
minimum support from the unusually low ranks in this corpus.
These conclusions depend on the recorded projections and game evidence.
The private graph and full residual networks are outside this release.

| Query 143 | Free projected components | Nonzero steps on paid caps | Integrality bound | Minimum equal slots |
|---|---:|---:|---:|---:|
| Meeting | 2,692 | 2 | 8,668,526,117 | 60,679,682,819 |
| Paired | 2,656 | 2 | 48,386,723 | 48,386,723 |

The first three [registered attempts](raw/history/runs.json) each produced
the same sixteen records. The first hit an enumeration limit, the second
timed out after twenty minutes and the third still exceeded the class
limit on a refined network. The [fourth method](raw/PLAN.md) recovered
the lattice without enumerating all plans. It finished in 7 min 22.48 s.
This is a change of task, so the durations do not measure a speedup.

The [independent small checks](small/README.md) include 336 additional
rooted games with 379 nonzero increments, and a [quadratic
construction](small/QUADRATIC.md). The [sampling study](sample/README.md)
shows why a long uniform table need not cost much randomness. For the
meeting witness an interval sampler uses three independent fair bits
**on average**. There is no corresponding three-bit worst-case bound.

## Why divisibility is insufficient

Every feasible equal-slot table passes the lattice test. The converse
can fail even on a directed tree with unreachable demands. The
[decision reduction](proof/DRAW.md) gives instances with arithmetic
period one whose optimum requires exactly D or 2D slots. Deciding
feasibility is NP-complete for every fixed positive D. With a supplied
optimal price and maximum flow it is fixed-parameter tractable in the
number of free residual components containing purchases.

## Slots, plans and random bits

The shortest uniform table, the fewest distinct plans and the least
mean number of fresh fair bits are different objectives. For the
[separation examples](fair/README.md), sampling a single plan can require
only two bits on average even when any optimal law representable in a
shortest table needs a growing number of bits. The [bound on the
denominator](fair/SLOTS.md) quantifies the extra slots required to
achieve two mean bits on that family. These are analytic examples.
The three-bit result above concerns a particular way to sample the archived law.

## When the plan is fixed but the sampling algorithm is free

In the meeting game for query 143 a second recorded cut excludes a
fourth projected signature by 5,327 units of its weighted cost. This
forces three probabilities across **all** optimal laws. The [projection
proof](meeting/README.md) then determines the best possible cost of a
single draw from independent fair bits with no carried entropy.

| Sampling rule | Minimum mean bits for this game |
|---|---:|
| Arbitrary decision tree | 2.9848624454 (rounded) |
| One interval per plan on the minimum grid | 3 |
| Intervals on the first grid beating 3 | 3057/1024 |

The arbitrary-tree minimum is attained by the archived law with the
classical Knuth–Yao decision tree. With a single contiguous interval
per plan, beating three requires a grid at least 128 times as large.
The [grid argument and counterexample](meeting/SLOTS.md) explain what
changes when the same plan may own several off-grid pieces. These
claims are conditional on the cut and face records. The corresponding
test does not settle the paired game.

## Verification

Run from this directory in a repository checkout.

```bash
shasum -a 256 -c SHA256SUMS
PYTHON=python3.12 bash verify.sh
```

This replays the attempt history, projection arithmetic, chain proof
controls, enumeration on small cases, the low-rank calculation and both sampling studies. See the
[proof checks](proof/CHECKS.md) for the distinction between direct
verification and computations conditional on stored evidence.
