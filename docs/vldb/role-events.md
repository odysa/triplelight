# Checking the price of a shared set of positive path queries

The [five demand packets](../../bench/vldb/unified/radical/results/spans/registry/README.md)
fix endpoint IDs, multiplicities and shortest **positive** distances.
Using those same packets, this study asks how much of each ordered
search an evaluator has to buy. Each reported minimum comes with
a feasible vector of prefixes and a matching lower bound verifiable
without a solver. This is a study of logical events. It exercises
neither a physical role index nor an HTTP endpoint.

```mermaid
flowchart LR
  subgraph before["Before · check only completed results"]
    A[Sorted SPO triples] --> B[17 weighted starts and 17 goals]
    B --> C[Reverse BFS over original IDs]
    C --> D[289 positive distances and weighted total]
  end
  subgraph after["After · also check each search price"]
    A --> E[Six complete event traces in each direction]
    E --> F[Check each distance against packet]
    D --> F
    F --> G[Minimal deciding depths for every root pair]
    G --> H[Prefix lengths certify upper bound]
    G --> I[Disjoint event pairs certify lower bound]
    H --> J[Require equality]
    I --> J
    G --> K[Replay paired and early stopping]
  end
```

## Frozen workload

Use the first predicate of a nonempty strictly increasing SPO
snapshot. Number its $n$ edges from zero in SPO order. For
$i=0,\ldots,15$ take edge $\lfloor in/16\rfloor$. Retain its
subject with weight $1+(i\bmod3)$ and its object with weight
$1+(i\bmod5)$. Append one extra copy of the first occurrence on
each side before sorting each side by ID then weight. Keep all
$17\times17$ occurrences in row-major order. The mass of the
whole product is $32\cdot47=1,504$.

The [reverse registry](../../bench/vldb/unified/radical/study/fixtures/registry.rs)
uses predecessor lists on the original IDs. The independent
[profiler](role_events.rs) traverses both directions under each
filter. All distances must agree, including zero for no positive
path. Even on the diagonal a return to the starting ID must cost
at least one edge. Each reachable occurrence contributes its two
weights multiplied, irrespective of the number of paths.

| Snapshot | Triples | Predicate edges | Distinct root IDs F × R | Positive occurrences | Weight |
|---|---:|---:|---:|---:|---:|
| 10M adaptive | 10,000,000 | 4,000,000 | 16 × 16 | 289 | 1,504 |
| Citations | 352,807 | 352,807 | 16 × 16 | 245 | 1,306 |
| GO-basic | 71,496 | 57,456 | 16 × 16 | 20 | 97 |
| YAGO compact | 299,694 | 10,896 | 16 × 14 | 42 | 222 |
| YAGO expanded | 1,001,790 | 10,896 | 16 × 14 | 42 | 222 |

The panels deliberately include positives from sampled edges and
retain duplicate occurrences. The two YAGO views differ in
dictionary, graph and predicate IDs. Their sampled distances and
event prices coincide. None of the five packets loses further
root IDs by folding **within** a side. Thus a difference in work
here reflects what happens inside a search. The packets do not
estimate gains from sharing more endpoint roots.

## Six ordered tapes

Count one event for a returned ID and one for each expanded list
end, including an empty seed. Resolve a pair by direct discovery in
either direction or complete exhaustion. **Literal** additionally
accepts a common actual ID in the two positive-arrival sets. The
profiler does not use the stronger overlap test. Each role uses
the entire tagged adjacency fiber, with equal empties grouped.
The filters are those in [the mask proof](role-masks.md).

| Name | Lists | Retained entries | Continuations |
|---|---|---|---|
| Raw | Original terms | All | Enqueue every fresh ID |
| Group | Role classes | All | Charge |
| Coalesced | Role classes | First of each joint cell | Charge |
| Cells | Role classes | Opposite minimum and first live joint cells | Global |
| Marks | Role classes | Opposite minimum and first live continuation classes | Global |
| Predicate | Role classes | As for Marks | Predicate |

Distinct class pairs are processed at first occurrence in the
ordered product. Unlimited retention means a paid proof stays
valid. Later duplicate pairs therefore require no purchases. For
each unresolved pivot **Paired** advances both cursors by one and
tests again. **Early** tests again after the forward step alone
and omits the reverse step if that suffices. These are different
algorithms. Stopping early can leave the shared reverse tape untouched.
An example with unit thresholds on both sides is a set of
$n$ distinct empty forward lists and one empty reverse list,
all under the Raw rule for a predicate present elsewhere. The
first reverse exhaustion suffices for the batch. Paired pays two,
Early pays $n$ and the optimum is one.

### How the literal frontier changes

A pair's certificate is the set of componentwise minimal depths
$(i,j)$ at which it is decided. The two axis points are its
one-sided thresholds $(a,0),(0,b)$, either first positive hits or
full exhaustion on a negative. Interior points are meetings. As
forward depth increases their reverse depths strictly decrease.

**Proposition.** For a fixed root pair use the common ID order and
any of the five grouped policies above. Let $\phi,\psi$ be the
[raw-to-grouped prefix maps](role-prefixes.md) before taking
maxima across roots. Map every raw interior corner by
$(i,j)\mapsto(\phi(i),\psi(j))$. Delete the images with forward
depth at least the new forward threshold or reverse depth at least
the new reverse threshold. The remaining points are exactly the
grouped interior corners. No two raw interior corners have the
same image. If $s=\min S(s)$ and $t=\min O(t)$, even this
clipping is unnecessary. Both axes map exactly and the two
staircases correspond point for point.

*Proof.* Temporarily remove direct thresholds. For a raw minimal
literal meeting, decreasing either depth by one kills all meetings.
By [literal equivalence](role-masks.md#exact-equivalence-at-every-cut)
its two positions must therefore increase the respective maps by
one. Its image is minimal too, since the image of a preceding
depth is exactly the preceding grouped depth. Conversely, choose
the first raw preimage of each coordinate of a minimal grouped
meeting. Both preimages exist because the maps have unit steps
and reach the ends. The resulting raw point is a minimal meeting
by the same equivalence. This gives a bijection.

The grouped direct depths are at most the images of the original
direct depths. Any meeting already dominated by a raw direct
threshold remains dominated. Clipping the remaining images thus
suffices. If a target is its incoming class minimum, every forward
list seeing that class returns this target first among its members.
Its first raw arrival is retained, and its grouped position is the
first direct hit. The reverse claim follows for the minimum source.
All earlier interior coordinates then stay strictly before the
thresholds. On a negative pair exhaustion maps to exhaustion, even
if a deleted tail makes the first preimage of the grouped end
strictly earlier than the raw end. ∎

A four-term example needs the clipping step. Let $3$ point to
$0,1,2$ and $1$ point to $0,2$, with no other arcs. For $(3,2)$
the raw direct thresholds are $(3,0),(0,2)$ and term $1$ supplies
$(2,1)$. Since $O(0)=O(2)$, the grouped forward search decides
at depth one and eliminates that corner.

## Why the minimum can be checked without max-flow

Place each ordered pair's certificate points in increasing forward
order. For every consecutive pair $(i,b),(a,j)$ the search depths
$x_s,y_t$ must satisfy

$$
 x_s\ge a\quad\text{or}\quad y_t\ge b .
$$

The omitted rectangle $[0,a-1]\times[0,b-1]$ contains no deciding
point. These rectangles cover all undecided points. This is the
[existing prefix cut](../../bench/vldb/crj/oracle/cut.py).

**Upper bound.** Publish prefix lengths for the two root sets.
Require that they cover a deciding point of each pair. Sum their
lengths.

**Lower bound.** Publish a positive integer count for some of the
clauses, with both root indices and both deadlines $a,b$. Regard a
count $q$ as $q$ pairs of event slots, one slot among the first
$a$ forward positions and one among the first $b$ reverse positions.
At each root independently, allocate the slots in increasing order
of deadline. This is possible exactly when the cumulative count
through each deadline is at most that deadline. Within a clause,
pair its two equally sized sets arbitrarily. All pairs are disjoint
in root-role positions. Every feasible prefix vector covers at
least one event of every pair since it covers that pair's clause.
The sum of counts is therefore a lower bound.

This is the bipartite matching certificate for a vertex cover with
prefix neighborhoods. Counts come from the flow on implication
edges. An incoming unit at a forward deadline $a$ can only be
supplied from a threshold at most $a$, with capacities equal to
the gaps between consecutive thresholds. The reverse side is
symmetric. Hence the cumulative conditions hold. Every flow path
crosses one forward-to-reverse implication, so its total equals
the minimum cut. The [checker](role_costs.py) independently
reconstructs the clauses, tests the cumulative inequalities and
requires exact equality to the upper bound. No flow or graph code
runs to verify these prices given the threshold records.

To check online work without simulating long known stretches of
identical pivot steps, let

$$
 d=\min_{(a,b)\text{ in the certificate}}
   \max\{0,a-x_s,b-y_t\}.
$$

It is exactly the number of paired rounds to the next proof.
When $d>0$ check that the pivot was unresolved after $d-1$
rounds. For Early, also test $(x_s+d,y_t+d-1)$ before charging
the last reverse step. The verified prices include both controls
and the best one-directional completion costs with the entire
batch assigned to that direction.

## Results

Each cell gives the minimum and the paired cost in logical events.

| Snapshot | Direct Raw | Direct Marks | Literal Raw | Literal Marks | Literal Predicate |
|---|---:|---:|---:|---:|---:|
| 10M | 223,541 / 447,082 | 223,541 / 447,082 | 30,156 / 49,602 | 30,093 / 49,602 | 30,073 / 49,568 |
| Citations | 1,544,455 / 2,553,200 | 1,522,740 / 2,519,178 | 326,490 / 599,162 | 318,670 / 584,048 | 318,670 / 584,048 |
| GO-basic | 416 / 832 | 384 / 768 | 416 / 832 | 384 / 768 | 384 / 768 |
| Compact | 127 / 254 | 119 / 238 | 127 / 254 | 119 / 238 | 85 / 170 |
| Expanded | 127 / 254 | 119 / 238 | 127 / 254 | 119 / 238 | 85 / 170 |

On 10M, moving from direct decisions to literal meetings makes a
much larger difference than folding roles. Global Marks reduces
the literal optimum by 63 events but leaves Paired unchanged.
For citations the intermediate literal minima are 318,752 for
Group, 318,709 for Coalesced and 318,671 for Cells. Marks removes
only one more event from the optimum. In the two YAGO views
the predicate policy removes 34 events beyond Marks. A physical
index must recover enough of this saving to pay for its predicate
checks. On GO-basic and YAGO, meetings do not improve the reported
minima or Paired. A forward-only plan already achieves these
minima. The $2\times$ guarantee against this proof family can be
tight on real arrays.

There are 1,901 interior corners on 10M, 1,918 on citations,
eight on GO-basic and three on each YAGO view in every mode.
The tied cardinalities hide changes to their actual depths.
The [full table](../../bench/results/role-prefix-panels/prices.json)
covers all 30 matrices and both proof rules per matrix.
The [witness bundle](../../bench/results/role-prefix-panels/proofs.json.gz)
contains the full staircases, prefix vectors and 15,620 nonzero
clause counts across the 60 minima.

## Reproduction

Verify certificates against the packets, script hash and published
thresholds without requiring graph files or a Rust compiler.

```sh
python3 -B -m docs.vldb.role_prices \
  | cmp - bench/results/role-prefix-panels/prices.json
```

This check verifies optimality **conditional on the threshold
records**. Matching distances alone cannot prove the thresholds.
To reconstruct both the raw and projected searches from the
[registered input hashes](../../bench/vldb/unified/radical/results/spans/registry/README.md#input-sha-256-values),
use a writable `OUT` and the five directories under `SOURCE`.
The standalone profiler is a full-memory offline audit. Use the
deduplicated SPO arrays. The largest input has 10 million triples.

```sh
rustc --edition=2021 -O -D warnings docs/vldb/role_events.rs -o "$OUT/role-events"
python3 -B -m docs.vldb.role_prices --rebuild "$OUT/role-events" "$SOURCE" \
  --proofs "$OUT/rebuilt.json.gz" > "$OUT/rebuilt.json"
cmp "$OUT/rebuilt.json" bench/results/role-prefix-panels/prices.json
python3 -B -m docs.vldb.role_prices --proofs "$OUT/rebuilt.json.gz" \
  | cmp - bench/results/role-prefix-panels/prices.json
python3 -B -m unittest docs.vldb.test_role_prices
```

The comparison includes hashes of uncompressed threshold records.
It does not require identical gzip implementations. The profiler
retains complete traces for all sampled forward roots and one
reverse root at a time, using 32-bit depths when three times the
triple count fits. Its RSS, scans and sort costs are outside the
event metric.

The [joint refinement and YAGO extension](role-refinement.md)
adds the shared-directory control, eight additional path panels,
and a verifier for physical search counters.

The [tests](test_role_prices.py) check all 511 nonempty directed
three-ID graphs, with and without an additional predicate loop,
and the four-ID clipping example. Independent positive distances
come from repeated relaxation. Python term and role tapes agree
with the Rust profiler on all 38,511 class-pair entries in
6,138 matrices. The five grouped variants check 31,305 canonical
endpoint pairs and exercise 995 clipped corners. A second check
uses 81 tiny cost instances with exhaustive vectors and round-by-round
replay. Mutating the upper or lower certificate rejects infeasible
prefixes, invented clauses, overlapping event charges and gaps.
