# What a censored work counter still reveals

Timed-out runs must stay in the experiment. A separate sensitivity
question is how often one arm could dominate the other on logical
work, if every incomplete counter had a nonnegative tail. This
audit complements the [fixed activation analysis](ACTIVATION.md)
and the [original report](README.md). The syntax assignment, Java
interpreter, limits, crossover and count gates remain unchanged.

```mermaid
flowchart LR
  subgraph Before
    A[Paired runs] --> B[Matched counts]
    A --> C[Refusals and attempted work]
  end
  subgraph Additional
    B --> D[Singleton work vectors]
    C --> E[Coordinate lower bounds]
    D --> F[Feasible directions by rank]
    E --> F
    F --> G[Joint class bounds]
    H[Deterministic prefix check] --> I[Separate sensitivity bounds]
    F --> I
  end
```

## Two explicit relaxations

Each eligible question has single and split work vectors with three
coordinates. They count searches including estimates, visited triples,
and recursive calls. In the [frozen execution loop](../../vldb/crj/reference/residual/SeparatorCount.java)
some counters increment **before** an interruptible operation. They
are attempted logical work. All three are monotone. An interrupted
vector is a componentwise lower bound on extending that same prefix
with exact arithmetic and relaxed resource guards. In particular a
compiler refusal charges its static estimate searches and no
evaluated triples. Its tail is unknown.

A completed arm supplies a singleton. For a timeout, work cutoff or
compiler limit, let each coordinate take any integer at least its
observed value. This is the **independent box** relaxation. It ignores
the remaining program, output size, deadlines and shared data. Some
points need not be physically realizable. Unsupported shapes stay
outside the box denominator. Completed answer conflicts and
inconsistent traces are reported and invalidate the audit.

The **stable-prefix** variant assumes identical static estimates, graph
iteration, and deterministic branch order in both arms. When a
completed split compilation contains no product, the entire execution
program, including cache identities, agrees with single. The same
holds when the syntax proof forbids a product even beyond a compiler
cutoff. In either case impose equal eventual work, leaving the
measured prefixes intact. An unreached but compiled product is
insufficient for this inference because node IDs and direct-map
memo conflicts may differ.

The [counter checks](../../../docs/vldb/cardinality/separator_censor.py)
compare all recorded coordinates in these linked cases. The shorter
attempt must be a prefix of the same operation sequence. Consequently
the two vectors are comparable componentwise. Compiled node counts
agree. A deterministic stop at the work limit, compiler limit or
completion cannot precede a strictly longer prefix in the other
arm. Two non-timeout outcomes for one such program must coincide.
All checks follow the actual guard order, including the one permitted
increment past one work limit. A timeout may fire at that same check.
Comparable counters alone cannot establish full trace identity.
The assumption comes from the equal program.

Neither relaxation interprets an absent output, projects runtime, or
predicts what a larger physical execution will do. The optional
stable-prefix analysis narrows possible logical work classes only.
It gives no answer verification credit. A fixed compiler limit can
itself be decisive for completion while the modeled work direction
remains unknown.

## Sharp bounds for these relaxations

For each coordinate let x and y be the single and split lower
endpoints. Their upper endpoints X and Y are either equal to the
lower endpoint or infinite. A negative split-minus-single difference
is possible exactly when y < X. A positive difference is possible
exactly when x < Y. Equality requires x ≤ Y and y ≤ X. Choosing
feasible signs independently gives every feasible direction in the
box. The stable-prefix equality cases allow only ties.

Use four classes. A win (`less`) means a weak decrease in all three
coordinates and a strict decrease in at least one. A loss (`more`)
is the reverse. Both directions among coordinates give `mixed`.
Identical vectors give `equal`.

Let Aᵢ be the set of feasible classes on question i. For any subset
S of classes, the sharp minimum number assigned in S counts those
i with Aᵢ contained in S. The sharp maximum counts those i with
Aᵢ intersecting S. Each bound separately is attained by choosing
outside or inside S whenever possible. Individual extrema need not
be simultaneously attainable.

The fifteen subset intervals exactly characterize feasible joint
histograms within a relaxation. To see sufficiency, take a proposed
nonnegative integer histogram summing to the number of eligible
questions. Make that many labeled slots for each class and let a slot
use any question supporting its class. Any subset of slots represents
some set S of classes. Its size is at most the total demanded in S,
hence at most the number of eligible neighbors by the upper inequality.
If a maximum matching leaves a slot free, follow alternating edges
from it. A free reachable question gives an augmenting path. Otherwise
every reachable question is matched to a different reachable slot,
with at least one additional free slot on that side. This contradicts
the neighbor inequality for the reachable slots. The construction
therefore fills all slots. This is the ordinary bipartite matching
criterion, applied here to make the sensitivity bounds jointly
testable.

For the contrast wins minus losses assign values 1, −1 and zero to
win, loss and the remaining classes. Sum each question's minimum or
maximum allowed value. Under independent question completions these
bounds are exact even if separately optimized win and loss counts
would conflict. Neither relaxation estimates a probability or a
confidence interval.

## Frozen synthetic stress check

The [arithmetic replay](censor.json) enumerates all 2,916 pairs of
three-coordinate endpoints in {0, 1, 2} with each arm exact or open.
Completing endpoints on the grid through three already realizes every
sign because strict separation needs at most one extra unit above
the larger endpoint. It compares all 680 multisets of three nonempty
class sets to all 20 histograms of mass three and verifies the joint
criterion and linear contrast by direct assignment.

The same replay artificially hides tails on every matching tiny
measurement. Replace each coordinate by its minimum with a common
cutoff. If any coordinate of that arm changed, treat **all** its
coordinates as lower bounds. This deliberately discards information
available from knowing the clipping rule itself. The operation is
arithmetic on previously measured counters, without injecting a live
timeout. The control has 3,420 paired counts and twelve unsupported
shapes per memo setting. The true classification is retained by both
relaxations in every case.

| Memo | Cutoff | Pairs with an open arm | Independent wins | Stable wins | Stable losses |
|---|---:|---:|---:|---:|---:|
| Normal | 10 | 2,988 | 8–2,866 | 8–2,549 | 379–2,958 |
| One slot | 10 | 2,988 | 8–2,866 | 8–2,549 | 380–2,958 |
| Normal | 1,000 | 4 | 461 | 461 | 1,948 |
| One slot | 1,000 | 4 | 534 | 534 | 2,108 |
| Normal | 10,000 | 2 | 461 | 461 | 1,948 |
| One slot | 10,000 | 3 | 534 | 534 | 2,108 |

At the smallest cutoff, 2,858 questions have both arms open.
At larger cutoffs every open pair already fixes its class.
The separate real compiler-limit controls at widths 11 and 30
are the opposite extreme. The split count completes and the
unsplit compiler refuses. Both relaxations allow all four work
classes. The fixed-budget completion gain survives this uncertainty.

## Reproduction

Generate the tiny traces in the [original replay](README.md).
Run the checks below from the repository root.

```bash
set -euo pipefail
r=bench/results/wd-cardinality-separators
shasum -a 256 -c "$r/censor.SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_separator_censor
nice -n 15 python3 -B -m docs.vldb.cardinality.separator_censor_checks \
  "$SCRATCH/tiny" | cmp - "$r/censor.json"
```

For a completed separate capture, retain the original observer and
control comparison alongside this additional report. Any contradiction
or failed supplemental admission gate returns a failure with its
diagnostic record.

```bash
nice -n 15 python3 -B -m docs.vldb.cardinality.separator_censor_report "$CAPTURE"
```
