# Pressure admission and departure-aware eviction

This is a prospective forecast study. Freeze the four
[synthetic generators](../bench/vldb/packed_study/admission_inputs.py)
and policy set before evaluating any new admission policy. The
six previously measured inputs are development data. No result
on them counts as held out. A synthetic held-out case tests
transfer across completion and width patterns only.

## Candidates and costs

Use the [existing pool](pos-pool-results.md) with the same
496 pages of 512 bytes each, 96 prefix slots, separate payload
and directory allocation, and [dyadic vector grants](pos-dyadic-proof.md)
with 64 views per submission. Preserve the previous independent
last-rank direct write and mandatory oversize split. When facing
page or slot pressure choose the **highest** score. Count each
extra split. An optional admission control also compares a new
nonterminal singleton with pending prefixes. If selected, it goes
straight to output and the pool retains its occupants. A pending
prefix that is currently being extended remains a possible victim.
All policies receive separate admission-off and admission-on runs.

Let a prefix have total width a and final frame width h, both
including entries. Its next logical rank is j. Let t be completion
ordinal and w total frame width. Define

```text
g(j) = w_j + 58 (t_j − t_{j−1} − 1).
```

This lower-bounds the intervening arrival volume through j using
the smallest journal weight. For each policy break score ties by
latest next arrival, then most occupied pages. The next arrival
is unique, including new singleton candidates.

| Label | Score |
|---|---|
| size | Occupied pages, the earlier policy |
| next | Next arrival time |
| area | `a g(j)` |
| step | `a [g(j)+h]` |
| two | `a [g(j)+g(j+1)+h+w_j]` when a second continuation fits, otherwise step |
| future | As two, deducting `58a max(0,now−t_{j−1}−1)` for elapsed intervening arrivals |

Use the two-step expression only when the ascending chain continues
through j+1 and the enlarged prefix fits in the entire arena after
separate page rounding. This discounts victims approaching a
mandatory release. Candidate inspection does not require a vector
of future cumulative volumes. At most two following logical
ranks and the last width and ordinal are consulted per candidate.

These scores come from [the departure identity](pos-departure-proof.md).
Consider a run with prefix width a ending at rank u and suffix
width b ending at v. The last widths are h and k respectively.
Splitting at u saves `2a(X_v−X_u)` in the area term, where X is
inclusive arrival volume. The reduction in the square term is

```text
h² − (h−a)² + (k−a−b)² − (k−b)² = 2a(h+b−k).
```

For a one-record suffix `b=k`. For two records `b−k=w_j`.
This gives step and two up to the common factor two and the lower
estimate g. The formula describes a retrospective split at a fixed
future terminal. Pressure changes the future schedule. The scores
are heuristics with no approximation guarantee. In particular
some of the credited waiting may already have happened.

## Evaluation

The primary comparison is two with admission enabled against size
with admission disabled. Retain every other comparison irrespective
of that outcome. Report output pairs, actual forecast request counts
including vector splits and two file-end writes, logical copy volume
excluding kernel copies, granted pages, peak active and page counts,
direct bypasses, pressure and oversized cuts, and candidate
inspections. A reduced pair count alone does not establish a win
after vector splitting and staging bytes. There are no physical
writes, cold-cache measurements or timing claims.

Use the four previously measured placements on six development
graphs, separating 21 accepted choices from three counterfactuals.
Evaluate the remaining three prices separately on the same inputs.
Use inline output on the four seeded synthetic cases. Each starts
all chains, then advances randomly selected chains in bounded
bursts. Widths vary in a fixed palette independent of the order.

| Held-out geometry | Chains | Ranks per chain | Seed | Maximum burst |
|---|---:|---:|---:|---:|
| Bursts | 43 | 211 | 1499 | 19 |
| Slot pressure | 131 | 79 | 2011 | 1 |
| Large outliers | 29 | 317 | 2221 | 3 |
| Skewed arrivals | 19 | 461 | 2531 | 7 |

The earlier synthetic 4,896,750-frame stress trace remains an
explicit development scale check. The candidate conclusions must
distinguish simulated schedules from the worker measurements in
the original studies. No setting is promoted by this experiment.
