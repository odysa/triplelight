# Directional and mixed optima on real YAGO rectangles

We evaluated 54 queries on the [299,694-triple YAGO subset](../system-yago-v1/)
with direct graph equations, Jena ARQ 5.4.0 and PyOxigraph 0.5.13. Of 108
external attempts, 107 matched the typed targets. ARQ timed out on the original
`typed-targets` and succeeded on both reorderings. The native panel at revision
`6970eab1b94a4c56be38da709698a2d6f0930c3f` retained 901 exact results
and 17 memory-limit failures across 918 attempts, including diagnostics.
All 17 failures were on the original ordering of that same query.

The first cohort found **zero strict mixed optima**. We then looked for a
counterexample to directional dominance on the same real graph. The second
cohort contains **three strict mixed optima** under direct discovery and
**18 under unrestricted interior meetings**. This is an exploratory existence
result. The second cohort's selection deliberately concentrates shared
ancestors. Neither cohort estimates prevalence on a random sample.

```mermaid
flowchart LR
  subgraph Before
    Y[YAGO subset] --> G[Direct graph equations]
    G --> K[General rectangle cut]
  end
  subgraph After
    Y2[Same subset] --> F[Deterministic endpoint factors]
    F --> T[Typed reference and native panels]
    F --> C[General cut]
    F --> L[Compressed level sweep for two targets]
    L --> V[Cross-check optimal prefix costs]
    C --> V
  end
```

## Cohorts and controls

[The selector](../../vldb/yago/yago_family.py) orders anchors by decreasing
incoming cardinality, breaking ties by ascending IRI. One query file per
cohort was fixed before running the two external engines and the native
surfaces. The direct evaluator follows positive-length reachability with
a visited set and multiplies external witness counts. All queries are global
`COUNT(*)` over nonempty paths.

* [Family 1](family1/queries.json) includes four existing counts with a
  two-variable axis, plus two reorderings of `typed-targets`. Six probes
  connect members of the same `schema:location` by `yago:neighbors+` for
  all location anchors with at least 100 members. Six more connect members
  of the six largest `schema:memberOf` groups in which every member has
  a capital in the subset. Sixteen taxonomic probes start at direct children
  of the eight largest classes with a two-step ancestor. They target the
  children of either the parent or the grandparent on that chain. We minimize
  grandparent child count, breaking ties by the IRI pair.
* [Family 2](family2/queries.json) takes the first 20 classes with at least
  100 children and a sibling that has multiple immediate parents. For each
  class, select a shared parent with most children, then a sibling with fewest
  parents, breaking ties by the two IRIs. The source factor contains the
  class's children. The target factor contains the sibling's parents. All
  selected siblings have two parents here. One target is a common ancestor
  of the entire source factor. The second can require a separate negative
  search.

The [first profile](family1/rectangles.jsonl) has 32 distinct query shapes
after combining the two order controls with their source query. Some
memberships overlap or repeat, so these are not independent observations.
[The second profile](family2/rectangles.jsonl) has 20 shapes. Direct
discovery plus exhaustion reached a strict directional certificate in 19
of the first 32 and none of the second 20 under the
[weighted cover test](../system-yago-v1/#a-sparse-certificate-for-directional-optimality).
The remaining cases require a separate comparison. All costs below charge
one unit per edge or completed adjacency list on fixed per-role BFS tapes,
with IRIs ordered by Unicode scalar value. A pure direction can stop a root
early if all its demands have been discovered.

| Sibling | Forward | Reverse | Direct OPT | First exterior OPT | All interiors OPT |
| --- | ---: | ---: | ---: | ---: | ---: |
| 07 | 8,058 | 2,285 | 1,375 | 1,375 | 652 |
| 08 | 7,419 | 1,438 | 1,324 | 1,324 | 579 |
| 13 | 4,269 | 7,884 | 4,269 | 4,269 | 4,269 |
| 14 | 2,483 | 793 | 793 | 793 | 275 |
| 19 | 1,954 | 927 | 853 | 356 | 356 |
| 20 | 16,016 | 702 | 702 | 702 | 702 |

Call an optimum strictly mixed only if it beats **both** pure directions.
A tied plan can happen to use both, as in sibling 20. On sibling 07 the
direct optimum uses 1,154 forward events and reverse allocations 221 and 0.
With interior meetings it uses 383 forward events and reverse allocations
221 and 48. The [allocation ledger](family2/sweep.jsonl) preserves every
shape including ties. Over all 20, full meetings beat first exterior on
17. Distinct witnesses inside a path never multiply a result.

## Independent exact solution for two targets

A general cut supports arbitrary numbers of endpoints. With two targets
there is a second way to solve for optimal prefix lengths. Given $K$
total points in the per-pair certificate staircases, the
[solver](../../vldb/yago/yago_sweep.py) takes $O(K\log K)$ time and $O(K)$
space after building the certificates. This is an application of familiar
[geometric sweeps and segment trees](https://courses.cs.duke.edu/fall05/cps234/notes/lecture07.pdf)
to shared-prefix certificates.

For row $i$ and target $j$, write $g_{ij}(z)$ for the least reverse
purchase needed when forward length $z$ is bought. This is a nonincreasing
staircase. Its value at zero is finite and it eventually reaches zero.
Let $h_i$ be the maximum over both targets of the least forward length
needed when the reverse purchase is zero. Start with cost $H=\sum_i h_i$.

For every forward level $k=1,\ldots,h_i$, form the threshold pair
$(a,b)=(g_{i1}(k-1),g_{i2}(k-1))$. At reverse purchases $(x,y)$, level $k$
is unnecessary exactly when $x\ge a$ and $y\ge b$. Monotonicity ensures
that saved levels in each row form a suffix. Consequently their total is
attainable by choosing the shortest feasible prefix independently for each
row. This gives the exact optimum

$$
 H+\min_{x,y\ge0}\left(x+y-\sum_{a\le x,\,b\le y} w_{ab}\right),
$$

where $w_{ab}$ is the number of levels with threshold pair $(a,b)$.
Consecutive levels between two forward breakpoints have identical
thresholds. Merge the two staircases at their breakpoints and add each
interval length as one weight. This needs $O(K)$ intervals without
expanding the forward tapes. Sorting and accumulating identical thresholds
costs $O(K\log K)$.

A minimizer uses zero or a threshold on each axis. Above a threshold and
below the next, raising a purchase increases cost with no new saving.
Sweep $x$ in increasing order. The ordered $y$ values start at their
coordinate cost. An active threshold $(a,b)$ subtracts $w_{ab}$ from the
suffix $y\ge b$. In adjacent differences this is one point decrement.
A tree node stores the sum of its differences and its cheapest nonempty
prefix. Concatenation takes the cheaper of the left minimum and the left
sum plus the right minimum. Therefore a point update takes logarithmic
time and the root yields the minimum and a witness $y$. Evaluate after
all updates at the same $x$, recover forward lengths and verify every
certificate. The all-forward solution covers the case before the first
positive $x$ breakpoint.

The sweep and general cut agree on all 40 real instances spanning direct
and full interior meetings. The solver consumes their common certificate
tables. The separate rectangle cut also agrees on direct costs. These
two-column checks explicitly construct both certificates for each row.
The wide control uses the sparse rectangle solver throughout. In aggregate,
415,770 forward levels compress to 21,810 intervals and 11,266 distinct
thresholds for direct certificates. Full meetings use 33,125 intervals and
11,686 distinct thresholds. Aggregate OPT goes from 30,513 to 24,816.
Building reachability tables and enumerating interior witnesses can be
expensive and is excluded from prefix cost. These totals give no wall-time
speedup guarantee.

[Exhaustive verification](family2/exhaustive.json) covers all 20 legal
staircases with thresholds in 0 through 3 for each of four pairs. On
$20^4=160,000$ matrices the optimum matched enumeration of all 16 possible
reverse vectors with minimal feasible forward purchases.

## Native incident and independent ablations

For `typed-targets` the two BGP inputs bind 10,896 type witnesses and 465
class targets before the path runs. The release's [axis check](https://github.com/odysa/triplelight/blob/6970eab1b94a4c56be38da709698a2d6f0930c3f/crates/triplelight-exec/src/path/source/factors.rs)
requires two fixed terms in each axis. The type witness has two variables.
Even with `TL_CRJ_FACTOR=retire` this bypasses the count shortcut. The
[product guard](https://github.com/odysa/triplelight/blob/6970eab1b94a4c56be38da709698a2d6f0930c3f/crates/triplelight-exec/src/bgp/product/mod.rs)
tests the exact size before extending 465 rows to 5,066,640. Five 8-byte
slots per row give $465(10896+1)5\cdot8=202,684,200$ bytes. The comparison
with available budget can fail before any reservation attempt, so a
zero refusal counter does not imply the query fit.

| Original count with paired and retirement | Observed outcome |
| --- | --- |
| 128 and 193 MiB | Memory limit before the full product |
| 194, 208, 240 and 256 MiB | Product admitted, CRJ capacity fallback, overall memory limit |
| 288 MiB | Correct 34,862 with 290,467,920 peak reserved bytes, 1,266,660 distinct pairs and 119,312 events |

At 128 MiB, `TL_CRJ_SUPPORT=bits` and `scalar` both reported incomplete
support propagation. The implementation allows at most 87,381 marks under
this budget with an absolute cap of 131,072. A single reverse traversal from
`schema:Thing` spans 132,878 vertices including its seed.

Moving the path between the two patterns preserves every mapping and
multiplicity. The two operands are independent mandatory triple patterns
and the connecting path is an inner join. The [forward ordering](family1/queries.json)
first expands 10,896 type witnesses to 99,162 path rows, then tests class
membership. Its peak reservation was 9,088,512 bytes. It passed at 9 MiB and
failed at 8 MiB in the sampled settings. The reverse ordering expanded
465 class anchors to 347,194 rows before joining to types and peaked at
37,778,496 bytes. These are tracker reservations, distinct from process RSS.
All original failures remain in the primary denominator. The separate
43-attempt incident study and its published-driver replay both give
23 correct answers and 20 memory limits.

### Timing and counters

The [native archive](native.json.gz) holds original per-request JSON,
memory and path counters, branch plans and the incident study. End offsets
associate each probe with zero or more diagnostics. Startup stderr is
excluded to keep local paths private. The [summary](summary.json) lists
all queries on which the retirement arm lost. Primary runs use a single
sequential pass in fixed policy order on a shared Darwin host. Subject
processes restart by arm, without page-cache eviction. The numbers are
diagnostic and unsuitable for drawing a system ranking.

| Cohort | Interface | Successful pairs | Median paired wall / retire wall | Slower with retire |
| --- | --- | ---: | ---: | ---: |
| 1 | Embedded IDs | 33 | 1.991 | 10 |
| 1 | Embedded owned | 33 | 1.241 | 12 |
| 1 | HTTP | 33 | 3.041 | 3 |
| 2 | Embedded IDs | 20 | 0.977 | 11 |
| 2 | Embedded owned | 20 | 1.107 | 7 |
| 2 | HTTP | 20 | 1.051 | 9 |

The observed timing ratios vary with cohort and interface. The separate instrumented IDs runs use
`TL_CRJ_FRAME=carry` and `TL_RELATION_WINDOW=adaptive` for nondefault modes.
Of 34 shapes in family 1, one failed before traversal, two reordered shapes
had an unbound endpoint and 31 emitted eligible path records. Retirement
consumed 28 as factored counts. All 20 in family 2 did so. Events below
aggregate only eligible completed traces. Physical term order can differ
from the logical oracle. The directional controls preserve ordinary execution
behavior and can continue beyond the shortest feasible one-direction prefix.

| Policy | Family 1 events | Family 2 events |
| --- | ---: | ---: |
| Forward only | 768,110 | 415,770 |
| Reverse only | 464,901 | 43,067 |
| Heuristic | 738,937 | 387,130 |
| Independent | 24,283,952 | 853,528 |
| Paired | 216,266 | 60,424 |
| Full meetings | 203,210 | 47,990 |
| Paired with retirement | 216,266 | 60,424 |
| Matching | 215,918 | 59,436 |
| Two matched | 216,662 | 58,170 |

## Reproduce

[The graph license and toolchain](../../vldb/yago/README.md) apply.
Offline tests need Python 3.11 or newer. The full driver needs the pinned
Git revision, Rust 1.100.0, uv, Maven, JDK 21 and a new private directory.
Use a clean shell without inherited TripleLight flags. The builder uses
one worker and external sorting. Primary queries use 128 MiB cache,
128 MiB per request, a ten-second timeout with four seconds of grace,
at most 250,000 rows and 16 MiB serialized results. The memory study
intentionally varies the request budget. Run from the repository root.

```sh
python3 -B -m unittest discover -s bench/vldb/yago
python3 -B bench/vldb/yago/yago_receipts.py bench/results/system-yago-v2
bash bench/vldb/yago/replay_family.sh "$NEW_PRIVATE_DIRECTORY"
```

The driver writes current timings and failures into the private directory.
It validates immutable targets and logical costs against the published
receipts. The incident replay covers all initial settings in their original
order, retaining new results separately. No policy here changes the engine
or defaults.
