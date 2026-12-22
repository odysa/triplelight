# What the six WDBench sweeps measure

**Meeting had the lowest sum of successful clocks on the eligible subset.**
The [complete tables](vldb/corpus-tables.md) show a smaller difference
against the same-build independent search than against the frozen main
build. Even giving every eligible query zero latency cannot explain the
observed p99 difference from that main build.

## Population

The [protocol](crj-corpus.md) fixes 2,658 submissions on
1,253,567,798 triples, a 60 s timeout, output and memory caps, and one
four-vCPU GCP boot. The 15 sweeps comprise the historical main control
`8627e703` in two modes, an embedded diagnostic `25b1457a`, and one
`83c9f768` executable per interface with six policies. Each pass has
the same query order. The runs do not overlap. The table lists actual
start times in UTC in December 2026. The historical control is pinned
to the main revision used at registration. A later build needs a new
comparison.

```mermaid
flowchart TB
  subgraph Before
    A[One submission stream] --> B[Control, observer and Meeting]
    B --> C[Matched clocks]
  end
  subgraph After
    D[15 full streams] --> E[Rebuild every answer and failure ledger]
    F[Independent typed references] --> E
    G[Observer cohort] --> H[Split active and outside clocks]
    E --> H
    E --> I[Six order, deadline, I/O and influence reports each]
    H --> J[Eight control pairs per interface]
    J --> K[Nearest-rank constraints on both clock populations]
  end
```

All 39,870 attempts have an outcome. Each sweep completes the same
1,211 queries (45.56%), with 8,880,047 rows and 110 empty bags. The
[independent replay](vldb/rescore_full.py) matches every completed
bag. Its disjoint accounting gives 1,065 cases and 8,201,720 rows to
Jena, eight and 22,073 to the earlier HDT-only set, and 138 and 656,254
to the supplement. The [reported sources](vldb/rescore.py) remain
separate from count-only checks. Each sweep has 1,447 incomplete
attempts. A refusal, unsupported blank term or time limit supplies no
typed bag.

The observer identifies ten queries before looking at candidate clocks,
totalling 27,227,058 demand rows and 416,443 distinct pairs summed by
batch. Nine have complete typed answers with 22,082 rows. The remaining
`c2rpqs/143` has an independent cardinality of 709,993. A transition
from timeout to output refusal is still a failure to deliver. Actual dispatch in each uninstrumented process remains unknown.

## Separating the workload and the operator

* Embedded Rust sums on the nine cases are 45.927 s for main, 9.057 s
  for independent bidirectional search, 9.048 s for paired traversal,
  and 8.558 s for Meeting. The last reduces the sum versus independent
  by a factor of 1.058 and wins nine of nine. It loses two cases
  versus paired.
* HTTP sums in the same order are 46.326, 9.070, 9.172 and 8.732 s.
  Meeting wins seven of nine versus independent. It loses 36.2 ms
  on `c2rpqs/132` and 18.9 ms on `c2rpqs/123`. The sum ratio is 1.039.
  Forward-only also improves by a factor of 5.085 over historical main
  on this subset, so that larger contrast cannot identify a gain from
  bidirectional scheduling.
* The fastest observed complete embedded job by wall time is
  independent at 2,381 s, just one second ahead of heuristic, at
  whole-second resolution. Meeting takes 2,449 s. Over HTTP Meeting
  takes 5,440 s versus 5,547 s for the historical build, yet is slower
  on 728 of 1,211 completions and the median increases from 13.356 to
  13.688 ms. The deadline ledgers keep near-timeout failures visible.

Typed clocks measure different work. Embedded timing ends after ID
visitation. HTTP includes a fresh connection and full response.
Request wall clocks include failures and supervision. Job rates divide
by the complete process interval including gaps and restart overhead.
HTTP restarts 531 or 532 times. Embedded processes each reach the
12 GiB cgroup limit including file cache. There are no observed OOM
kills. Neither a cgroup high-water mark nor a query budget measures
operator heap in isolation. The passes mix page residency and machine
history. Use the [per-policy I/O ledgers](../bench/results/crj-corpus/io)
and the [restart and influence checks](../bench/results/crj-corpus/influence)
to examine sensitivity. One pass cannot separate the intervention from
worker age, order, caching, contention or build effects. No uncapped
completion, concurrency or cold-cache claim follows. Edge visits, event
prices and scheduler costs require the separate instrumented trials.

## A finite-sample test for attribution

This analysis was developed after measurement. Fix an interface and a
population, either successful clocks or all attempts. Use integer
nanoseconds. Hold the identities of the outside queries and their
completion status fixed. Let their baseline clocks in sorted order be
`x[1..B]`. Allow the active cohort to supply `m` free clocks with any
nonnegative values. The target has `N=B+m` clocks. The three nearest
ranks are `ceil(Np/100)` for `p` in `{50,95,99}`.

**Floor.** With outside clocks unchanged, placing all free clocks at
zero attains the smallest possible value at every rank simultaneously.
At rank `k` it is zero if `k≤m` and `x[k−m]` otherwise. Allowing one
additional active completion cannot raise this floor, since the
nearest rank increases by at most one. Thus even allowing ten
instantaneous successes gives a main-based p99 floor of 3,416.971 ms
embedded and 3,061.867 ms HTTP. Meeting records 3,259.173 and
3,012.949 ms respectively. The result survives the most favorable
change in active completion count.

**Minimum number of outside clocks that must move.** Pin the three
target ranks to their observed values as singleton intervals. At each
intermediate rank use the closed interval between its adjacent
anchors. Use zero and infinity at the ends. Tied anchors are legal.
An assignment of one value per interval, sorted within equal
intervals, realizes the quantiles exactly. Conversely, every sorted
realization fills these slots.

Match as many unchanged outside clocks to intervals as possible.
Both endpoints of the intervals are nondecreasing. On each slot,
discard clocks below the lower endpoint and take the earliest eligible
clock if one exists. A discarded clock cannot fit later. If the first
eligible clock would be used later and another clock used here,
exchange the two. The larger clock fits the later upper endpoint
and is at least the clock it replaces. If either is unused, move or
replace it without losing a match. This proves greedy optimality by
induction. Extend any maximum matching with the remaining changed
clocks and free values in arbitrary remaining slots. The minimum is
therefore `B` minus the matching size.

**Minimum total absolute displacement.** This is a separate optimum.
For any sorted realization, uncrossing two outside assignments cannot
increase the sum of absolute differences. Sort the outside clocks
once. Their best values for fixed slots are projections onto the
intervals, which respect order. Free clocks complete any gaps. For
the first `i` slots with `j` free slots let `D(i,j)` be the minimum
displacement. Start at `D(0,0)=0` and exclude invalid states. The two
choices are

```text
D(i,j) = min( D(i−1,j−1),
              D(i−1,j) + distance(x[i−j], interval[i]) )
```

The answer `D(N,m)` takes `O(N(m+1))` time after sorting and `O(m+1)`
space by descending updates of `j`. The matching and displacement
proofs use elementary ordered matching and absolute-distance
uncrossing. The application here is a check on attribution to a
measured cohort. Neither extremum identifies the actual changed
queries or an underlying cause.

For the three simultaneous successful quantiles in the main to
Meeting comparison, at least **39** outside embedded clocks and **3**
outside HTTP clocks must change. The minimum total displacements are
252.241 and 49.274 ms. For all attempts the minima are 89 and 20
changed clocks, and 13,959.586 and 7,336.150 ms displacement. The
[full certificate](../bench/results/crj-corpus/attribution.json)
includes all pairs and exact nanoseconds. The
[small-instance test](../bench/vldb/crj/test_corpus_attribution.py)
checks both objectives against independent exhaustive assignments.

## Reproduce

Run at the repository root. The [matrix checker](../bench/vldb/crj/corpus_matrix.py)
regenerates all 24 auxiliary ledgers and the primary summary before
verifying the certificate. The tables separately require a new
independent answer replay and bind all 15 archives, worker digests,
time intervals and outcome counts. The final command emits every
paired status and comparable delta for the indicated policy.

```bash
set -eu
r=bench/results/crj-corpus
c=bench/vldb/crj
t=$(mktemp -d)
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
python3 -B "$c/corpus_matrix.py" "$r" --verify "$r/attribution.json"
python3 -B -m docs.vldb.rescore_full > "$t/replay.json"
python3 -B -m docs.vldb.corpus_tables "$t/replay.json" > "$t/tables.md"
cmp "$t/tables.md" docs/vldb/corpus-tables.md
python3 -B "$c/corpus.py" "$r" --complete --rows full-crj1-http-meeting > "$t/paired.tsv"
```
