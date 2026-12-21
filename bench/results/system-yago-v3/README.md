# A query-selected meeting vertex for competitive reachability counts

When the source pattern is `?s p A` and the path is `?s p+ ?t`, the
object `A` names a promising meeting vertex. We tested keeping an arrival
flag for that vertex alongside the first two exterior labels. With initial
matching, this saved **14.95%** of logical events on the original 20 YAGO
sibling probes and **8.18%** on the next 20 ranks. One of those new queries
regressed. The simpler marker alone was within four total events of the
combined policy in each group. These are logical counts on a deliberately
concentrated workload. They give no estimate of system latency.

## Scope and provenance

[The protocol](protocol.json) and [new queries](queries.json) were fixed
locally before running the next 20 ranks. The SHA-256 digests are
`9527e678635aabd82403491d49375b0b8a13a5dab203e38455fdab6978e90530`
and `75a4110dbbdc54206c5680c26f05c94b0e4aec6efd2b6f2cf3883cf8ae0122bd`.
There was no external timestamp service. The marker rule was motivated by
the [original results](../system-yago-v2/) and exploratory checks of the
first 20 sibling queries. Structural degrees of some later classes were
already visible. We used the original selector without changing its ordering,
including its IRI tie breaks. The rank expansion tests transfer within a
single graph with overlapping ancestors and factors. Selection requires at
least 100 children and a sibling with more than one parent. All 40 selected
siblings happened to have two parents.

Both [Jena ARQ 5.4.0](arq.jsonl) and [PyOxigraph 0.5.13](ox.jsonl) agreed
with [independent graph equations](direct.json) on all 20 new global
counts, including the result variable and integer datatype. The first
36 targets and their external journals come from the previous two
cohorts. All 56 profiles total 765,786 candidate endpoint pairs and 37,371
positive pairs on the [299,694-triple YAGO subset](../system-yago-v1/).
The 16 class probes were chosen by query shape from the first cohort.
Only they and the sibling probes contain the required fixed source object
on the path predicate.

The YAGO team at Télécom Paris distributes [YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5)
under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
The [source protocol](../../vldb/yago/README.md) documents the subset
and attribution. See [Suchanek et al.](https://doi.org/10.1145/3626772.3657876).

## Charged arrivals and disjoint groups

```mermaid
flowchart LR
  subgraph Before
    A[Unpaid columns] --> B[Exterior label index]
    B --> C[Find disjoint column or pay remaining mass]
  end
  subgraph After
    D[Unpaid columns] --> E{Reverse reached A}
    E -->|No| F[Unmarked index]
    E -->|Yes| G[Marked index]
    F --> H[Probe for every row]
    G --> I[Probe only until forward reaches A]
    H --> J[One pivot or one bulk payment]
    I --> J
  end
```

A role and endpoint identify one retained deterministic BFS tape. An
edge and a completed adjacency list each cost one unit. Vertex order is
by Unicode scalar value of the IRI. The marker is fixed before the first
purchase. Both tapes must actually reach it via a nonempty walk. Ordinary
labels are the first $k$ distinct arrivals outside the original endpoint
union. Reaching `A` neither consumes nor releases an extra ordinary label
slot. If it occurs within the first $k$ exterior vertices it still occupies
its normal slot.

The [reference implementation](../../vldb/crj/twolabel/product.py)
splits the [existing dynamic index](../../../docs/crj-bounded-meet.md)
by the column flag. Each unpaid column occupies exactly one index.
Search unmarked columns for a label set disjoint from the row's. If that
fails and the row has yet to reach `A`, search marked columns as well.
A row that reached `A` can already pay every marked column. A failed
search therefore proves every remaining column reachable. Add the row
weight times the total unpaid column weight exactly once. A pivot leaves
its index before advancement, so a change of flag or label cannot make
one column payable twice. Restore surviving columns only for future rows.
All rules for exhaustion and diagonal identities stay in force.

This adds at most one disjointness lookup per pivot search and a second
index header. The number of indexed memberships stays linear in the
column count. In this Python model the flag is observed through the
existing visited set. There is no measured memory reduction. Each positive
proof composes two correctly oriented walks or discovers one endpoint
directly. For the positive closure a seed alone never proves a cycle.
The [SPARQL path semantics](https://www.w3.org/TR/sparql11-query/#propertypaths)
count each reachable pair once, while outer factor multiplicities still
multiply.

Let OPT minimize the sum of prefix lengths for exactly these witnesses,
direct arrivals and exhaustion. A marker adds a staircase point at the
two charged arrival times. For every paired advance the current prefixes
leave its pivot undecided. Any feasible offline allocation must exceed
at least one current length, by monotonicity of the witness predicate.
Charge the pair of events to that next offline event. After advancement
the charged event is behind its cursor forever. This injection proves
work at most twice OPT, including the initial matching. The final online
prefixes are feasible, hence work is at least OPT. The guarantee assumes
retention, a fixed orientation and common tape order. It excludes label
lookups, visited sets, term decoding and index maintenance.

**Important comparator limitation.** A successful `?s p A` factor already
proves the edge from that source to `A`. A plan allowed to reuse this fact
can pay the entire target `A` immediately and every other column on a
reverse arrival at `A`. This stronger comparator charges different prefixes.
The bound above does not transfer to it.

## Why combine a marker and ordinary labels?

For any fixed $k\ge1$, take $n\ge k$ sources, each with successors $C,A$
in that order. There are two blocks of $n$ targets. The first block has
predecessor $C$ alone. The second has $k$ earlier dead predecessors and
then $A$. The same $k$ decoys may be shared by every second-block target.
All targets point to the same sink $D$ outside both blocks. There are
no other edges. The two outer patterns `?s p A` and `?t p D` select precisely
these factors. Every demanded pair is positive.

Only `A` lies inside a source-to-second-block path. The first $k$ exterior
labels miss it on every such reverse tape. Only $C$ lies inside a
source-to-first-block path, which a marker-only policy misses. Each
restricted policy therefore needs at least $n^2$ direct events. Every
arrival at a demanded opposite endpoint pays one specific pair in the
missed block. Exhaustion cannot provide a cheaper positive proof.
Buying all forward tapes costs $O(n^2)$ for fixed $k$.

**One exterior label plus the marker reaches full-meeting OPT exactly.**
Buy two events at each source, one at each first-block target, and $k+1$
at each second-block target. The total is $(k+4)n$. For the matching lower
bound, partition roots into disjoint triples comprising one source and one
target from each block. A direct second-block hit costs at least $n+5$
forward events or $2k+3$ reverse events, either at least $k+4$. Otherwise
meeting there needs two forward events and $k+1$ reverse events. The
first block needs at least one more reverse event or a direct forward
purchase of at least four events in total. Each triple therefore costs at
least $k+4$, even with unrestricted internal meetings.

[The complete adversarial replay](split.jsonl) tests $k=1,2$ and six
sizes through 64, with both target block orders and both matching
settings. For two decoys and 64 sources, the two-label, marker and
combined optima are 4,608, 4,480 and 384 events. The combined schedule
uses 512 events with the later block first and matching enabled, and 760
with matching disabled. The shared vertex can be placed beyond any
fixed exterior-label limit. This construction gives no separation from an unrestricted
choice of $k$ labels or from an index of all reachability answers.

## Evaluation and negative results

The [full ledger](profiles.jsonl) includes both a grouped streaming schedule
and a dynamic-index schedule. The former warms each initial pair by one
step. The latter advances initial matching pairs until decided. Tables use
the latter with a fixed pivot rule across policies. Offline sibling costs
agree between the general prefix cut and the [two-target sweep](../system-yago-v2/#independent-exact-solution-for-two-targets).
We also validate each retained-label comparator against independently
reconstructed arrival ranks. The class controls use the sparse rectangle
cut and omit all-interior expansion.

| Sibling ranks | Rule | OPT | Strict mixed | Full OPT ties | Plain work | Matched work |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 1–20 | Direct | 30,513 | 3 | 2 | 59,446 | 59,424 |
| | First exterior | 30,016 | 3 | 3 | 58,456 | 58,448 |
| | First two | 29,881 | 5 | 5 | 58,180 | 58,170 |
| | Marker | 25,646 | 18 | 12 | 49,488 | 49,478 |
| | First + marker | 25,640 | 18 | 13 | 49,486 | 49,474 |
| | First two + marker | 25,640 | 18 | 13 | 49,486 | 49,474 |
| | All interiors | 24,816 | 18 | 20 | — | — |
| 21–40 | Direct | 25,524 | 3 | 5 | 50,332 | 50,330 |
| | First exterior | 25,520 | 4 | 5 | 50,322 | 50,318 |
| | First two | 25,497 | 5 | 7 | 50,274 | 50,268 |
| | Marker | 23,547 | 13 | 11 | 46,164 | 46,162 |
| | First + marker | 23,545 | 13 | 11 | 46,156 | 46,162 |
| | First two + marker | 23,541 | 13 | 12 | 46,152 | 46,158 |
| | All interiors | 21,952 | 15 | 20 | — | — |

Strict mixed means cheaper than both pure directions. On the 16 class
controls, direct and first exterior had identical total OPT of 95,724
and zero strict mixed results. The marker lowered OPT to 90,026 with six
strict mixed results. Matched work was 189,862 direct, 190,664 first
exterior and 175,956 marker. Every marker improvement here came from
grandparent probes. The marker was a target on all eight parent probes.

On sibling ranks 1–20 the matched two-label schedule saved work on 18
queries after adding the marker and tied on two. On ranks 21–40 it saved
work on 14, tied on five and regressed on one. **Sibling 26** went from
402 pivots to 247. The first reverse prefix shrank from 541 to 150 events,
but the second grew from 2,412 to 2,806. Three additional forward steps
raised work from 5,906 to 5,912 despite reducing OPT from 3,278 to 3,110.
The plain schedule regressed by 22 events there. Full interior meetings
retain an advantage on 15 of 40 siblings, including gaps of 866 on sibling
33 and 761 on sibling 11.

The [summary](summary.json) records each comparison, every loss and
nearest-rank work/OPT quantiles. Median ratios for matched two labels
plus the marker are $587/301$ and $298/153$ respectively. The p95 and
p99 are both 2 in each group, so the worst-case bound remains visible.
The 40 cases are too few and too dependent for tail inference.

## Relation to prior work and reproduction

A common intermediary is established reachability machinery.
[Cohen et al.](https://doi.org/10.1137/S0097539702403098) derive 2-hop
labels for static queries. [O’Reach](https://doi.org/10.4230/LIPIcs.SEA.2021.13)
uses supportive vertices for positive and negative tests, and
[Waveguide](https://openproceedings.org/2015/conf/edbt/paper-362.pdf)
studies SPARQL path plans. Our narrow contribution here is the partitioned
count operator for a query-selected flag under charged arrival, its
separation from first-arrival retention, and the measured limits of this
choice. A production implementation and a wall-time advantage remain
unverified.

Run the offline checks from the repository root. The last command also
requires the pinned [YAGO replay dependencies](../../vldb/yago/README.md),
network access to the original distribution and a fresh directory.

```sh
python3 -B -m unittest discover -s bench/vldb/crj/oracle -t .
python3 -B -m unittest discover -s bench/vldb/crj/twolabel -t .
python3 -B -m unittest discover -s bench/vldb/yago
python3 -B bench/vldb/yago/yago_marker_report.py bench/results/system-yago-v3
bash bench/vldb/yago/replay_marker.sh "$NEW_PRIVATE_DIRECTORY"
```
