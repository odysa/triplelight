# Bounded cursor residency for factorized Competitive Reachability Joins

The current executor includes the opt-in [product schedules](crj-scheduling.md).
The bounded replays below used [the candidate engine](https://github.com/odysa/triplelight/tree/a26b5d53539ffef63c1755adf1945eb862224341).
See [the independent replay commands](../bench/vldb/crj/strips/README.md) for
the driver. Nothing here enables a production planner rule.

The opt-in strip scheduler handles global non-distinct `COUNT(*)` over an
independent product and a known single-predicate positive closure. Two
distinct endpoint variables must be bound by the factor producer. The
planner keeps other forms on existing evaluation paths. This includes
star, which can match an active-graph identity with no edge. A diagonal
under plus still requires a real cycle.

```mermaid
flowchart TB
  subgraph Before
    A[Independent weighted factors] --> B[Paired searches across the product]
    B --> C[Retain all opened roots and pivot verdicts until the count finishes]
  end
  subgraph After
    D[Reserve inputs and factor structures] --> E[Use the smaller distinct factor as columns]
    E --> F[Open at most K minus one columns]
    F --> G[Stream one row and certify cells]
    G --> H[Pay its weights and release its search and verdicts]
    H -->|Rows remain| G
    H -->|Strip complete| I[Add count and release all column searches]
    I -->|Columns remain| F
    I -->|All strips complete| J[Return one exact count]
  end
```

## Controls and scope

Start each fresh worker with `TL_CRJ=paired`, `TL_CRJ_FACTOR=retire` and
`TL_CRJ_STRIP=4` for a four-cursor cap. Omit `TL_CRJ_STRIP` for the ordinary
uncapped arm. The other compatible factors are `hub` and `two`, with one
and two exterior labels per cursor. Matching probes require extra retained
rows and are declined under the cap. A requested cap below two or malformed
text declines the experiment. With the strip variable set, generic row CRJ
and the BGP demand filter decline as well. A failed count cannot trigger a
second attempt with unlimited CRJ retention. The ordinary executor can
still fail its own query limits.

Let the factors contain distinct IDs $S,T$ and multiplicities $A_s,B_t$.
Use the smaller distinct side for columns, keeping target columns on ties.
When transposing, swap the actual forward and reverse probes before opening
any cursors. Thus every walk and every one-sided proof remains available
after exchanging roles. Keep the *entire* fixed endpoint set $S\cup T$ for
the exterior test in every strip. An endpoint in the next strip cannot
become an exterior label in the current one.

Each strip contains at most $K-1$ distinct columns. Stream one distinct row
at a time, recycling its seen set, frontier, cursor and verdicts together.
After each strip recycle the column cursors. During a strip a direct arrival,
exhaustion, or an allowed common exterior witness may settle cells. A positive
cell contributes its weight $A_s B_t$ once, including any duplicate witnesses.
Simultaneous exhaustion retires the column first, making it ineligible for
the row scan. A row scan converts global arrival ranks to strip-local ranks
before checking for live, unpaid columns. Columns outside that interval
belong to other strips. This partitions every product cell by strip and
preserves the usual discharge proof inside each strip. Empty products add
zero. The $2^{24}$ input-occurrence limit bounds the full product by $2^{46}$
even with duplicate weights.

## Work guarantee

Fix adjacency order, graph, closure orientation and one certificate family.
Count one event for each edge delivered and each list end, including an empty
list. Let $U_r$ and $U_c$ be the row and column costs in a global optimal
prefix allocation. Set $q=\lceil \min(|S|,|T|)/(K-1)\rceil$. For nonempty
products the paid work $W$ on a completed run satisfies

$$
\mathrm{OPT}\le W\le 2(U_c+qU_r)\le 2q\,\mathrm{OPT}.
$$

For each strip, copy the optimal lengths on its columns and all streamed
rows. Restricting the product preserves certificates because the traversal
order and global exterior test stay fixed. Each still-uncertified pivot has
at least one coordinate below this feasible allocation. The two unconditional
unit steps decrease its remaining integer deficit by at least one. A released
row has no further demands in this strip. Summing the strip bounds charges
each kept coordinate once and each streamed coordinate at most $q$ times.
Taking the maximum realized length over the copies of each root certifies
the original product, proving the lower bound. This is the paired covering
argument specialized to fixed-width strips, using the same exterior family
for the online operator and the oracle. The one-sided strip argument is in
[the reference analysis](crj-theory.md). The underlying greedy bound is due
to [Koufogiannakis and Young](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf).

The factor $q$ can be necessary. Take 13 rows with empty forward lists and
12 columns, each with 13 incoming edges from unrelated nodes. A row exhausts
in one event. The reverse list has no source and needs more than 13 events
to exhaust. Only the first column of each strip receives work. Buying every
forward list costs 13, whereas omitting any row requires exhausting every
reverse list. At $K=4$, four strips spend 104 events against optimum 13.
One strip spends 26. A repeated traversal counts even if prior work warmed
the storage cache.

## Memory and diagnostics

$K$ bounds **simultaneously resident role-root cursors**. One cursor can
still discover every reachable vertex. The directory records and slots are
charged to the query budget before growth, including an estimate for the
temporary overlap of old and new buffers. A finished table with more than
256 hash slots releases its buffers and charges. Smaller tables retain
charged capacity for reuse. Neither cursor count nor reservation bytes
guarantee a process RSS ceiling. Storage caches, allocator overhead, stack,
the ordinary fallback and other query operators need separate measurement.
A budget refusal abandons the whole staged count and drops its reservations.
Incomplete runs are excluded from competitive ratios.

The staged factor charge for $L$ input occurrences and
$h=\min(K-1, n_{left}, n_{right})$ uses 512 plus $128(L+h)$ bytes. This
allows for raw IDs, distinct-key arrays, weights, ranks, live column links
and groups. Two-label plans reserve another $4096(h+1)$ for group and
incidence maps, dense lists and temporary restores. The bounds are working
memory estimates. The original uncapped charge remains 512 plus $256L$
and the two-label allowance uses all right occurrences.

Set `TL_CRJ_LOG` only for diagnostics. `factor_request` records requested
staging bytes and `factor_bytes` records bytes actually reserved.
`peak_bytes` includes both staging and cursor state for a count. The timer
covers grouping the staged inputs, scheduling, and recycling, subtracting
probe intervals. Reading the original axes precedes this interval.
`slots`, `strips`, `completed_strips`, `transposed`, `peak_cursors`,
`row_admissions` and `column_admissions` report the cap, partitions and
residencies. `sources` and `targets` count touched roots in original roles.
`pairs` counts explicit pivots. `rows` is the product of occurrence counts.
`TL_CRJ_FACTOR_LOG` additionally reports complete answers and bulk counts.

For small private checks, set both `TL_CRJ_TRACE` and `TL_CRJ_TRACE_FACTORS`.
Capped traces use version 2. The factor fixture and inverse flag retain their
original roles. Pivots and events use execution roles. Each strip records
the cumulative round end, cumulative pivot end and its weighted count.
Per-root event indices restart at every admission. Uncapped traces remain
version 1. Trace caps and failed attempts can omit a trace. Keep all IDs and
trace files private.

## Local checks

```sh
cargo test --locked -p triplelight-exec --lib path::crj::rectangle::tests::strips
```

The independent test enumerates both source prefix lengths, then computes
the minimum feasible target allocation for each. With and without additional
exterior vertices, all 512 directed three-node graphs are checked under both
orientations, two weighted shapes, three certificate families and two slot
limits. These 24,576 cases compare exact counts, the paid-work inequality
and live cursor counts. A 32 by 32 complete bipartite fixture also checks that
a four-cursor run returns 1,024 under a 32 KiB working budget where uncapped
retention fails after staging. These are logical and reservation checks.
They establish no elapsed-time speedup or default admission rule.

## Paying a completed row across strip boundaries

A second ablation sets `TL_CRJ_STRIP_RETIRE=1` alongside a valid cap. In
the first strip where a streamed row exhausts, scan its unique positive
arrivals once. Within the current strip apply the ordinary unpaid-cell
test. Also pay every arrival whose global column rank lies *after* the
strip. Remove this row permanently from a successor list. Every later
reverse exhaustion checks membership before adding a row's weight. The
list costs one machine word per streamed key. Reserve against the larger
raw occurrence count before determining the actual distinct orientation.
The retired row leaves no live cursor.

**Correctness.** At entry to strip $j$, previous strips are complete, and
each removed row has all its cells paid or proved negative, including
those in strip $j$ and beyond. The remaining product for this strip is
therefore the live rows against its own columns. Reverse exhaustion settles
the current and remaining live rows of that column. It cannot pay an
already removed row. Forward exhaustion handles only unpaid cells of this
strip and the untouched later columns of this row. A positive closure
records the root only after an actual return path. Every unique arrival
has one global rank and contributes one product of occurrence weights.
In a simultaneous exhaustion, the column retires first, excluding the
current cell from the forward scan. The future columns are disjoint from
that column. This establishes the invariant for the next strip. Star
still declines the optimization before staging. Its possible zero-length
identity is outside this scan rule.

The verifier reports `strip_opt` as the sum of optimal cuts on the active
products at strip entry, excluding cells already settled across boundaries.
For each executed strip a copy of the global optimal prefixes on those
rows and columns certifies its active product. Summing those copy costs
gives `active_copy`. Each strip still performs legal paired rounds on
that product and the exterior test keeps the original endpoint union.
The maximum prefix seen on each role-root certifies the entire product,
including early settlements. Consequently

$$
\mathrm{OPT}\le W\le 2\,\text{strip_opt}
\le 2\,\text{active_copy}\le 2(U_c+qU_r).
$$

No comparison between the global optimum and the sum of the active
optima is needed. When every row exhausts in the first strip, $W$ is at
most twice the global optimum even with only two cursor slots. The
13-by-12 construction falls from 104 to 26 events at four slots.
`completed_strips` counts physically executed strips and `skipped_strips`
counts the remaining strips after early completion. `retired_rows` counts
unlinked rows. `future_answers` counts their positive **occurrences** paid
ahead. Version 2 private traces record `strip_retire` and only executed
strips. The count for a strip includes the suffixes paid during that strip.

## Fixed-order retention theorem

Fix the same row order and the same column order at every execution of
the product. At a boundary between consecutive columns in a row, use one
of the following maps on its forward prefix length $x$, where $L$ is
that row's exhaustion length.

| Map | Retained length |
|---|---:|
| Restart | $0$ |
| Remember exhaustion | $L$ if $x=L$, otherwise $0$ |
| Carry | $x$ |

These maps are nondecreasing in $x$ and pointwise ordered as shown.
Within a strip use carry. At its right boundary use restart or remember
exhaustion. Carrying exhaustion is a mathematical representation of the
row's completed suffix. It needs only a removed-row marker in the executor.

**Theorem.** For fixed monotone certificates for which exhaustion of either coordinate suffices, and a fixed sweep,
replacing any of these maps by pointwise higher maps cannot increase the
total number of paired rounds. This includes merging adjacent strips or
turning on early row retirement at the same boundaries.

**Proof.** For one cell, let $r(x,y)$ be the least integer $d\ge0$ with
$C(x+d,y+d)$ true. Extend a finite grid by clipping lengths at exhaustion.
The outgoing prefixes are $(x+r,y+r)$. For the higher-retention execution,
suppose the incoming coordinates satisfy $x'\ge x$ and $y'\le y$. Put
$a=x'-x$, $b=y-y'$ and $r'=r(x',y')$. Monotonicity yields
$r'\le r+b$ because the additional $b$ catches the second coordinate
up with the original certificate. Likewise $r\le r'+a$. Hence

$$
x'+r'\ge x+r,\qquad y'+r'\le y+r.
$$

The two nonnegative outgoing gaps even sum to $a+b$. A paid round starts
below both exhaustion lengths, so the actual outputs need no clipping. Apply the ordered
boundary maps to the first coordinate. Its order persists. At every cell
the only dependencies are the preceding column of this row and preceding
row of this column. A strip-major traversal respects both, so induction
from zero proves the comparison throughout the grid. Retired rows and
columns are equivalent to zero-round cells because exhaustion suffices
everywhere on that axis. Each paired round buys one column event. Summing
the final column lengths proves the claim.

This is a comparison of online schedules, separate from the covering
bound against an offline oracle. In the special case of unit thresholds
the paired updates resemble greedy matching. Vertex-removal arguments for
greedy matching have prior art, including [Tang, Wu and Zhang, Lemma 2.3](https://eprints.cs.univie.ac.at/6326/1/TowardsABetterUnderstanding.pdf#page=7).
Here the proof uses arbitrary staircase certificates and explicitly
ordered prefix-retention maps. Priority for this combination is open.

### Exact limits of the guarantee

The Rust `retire` policy preserves the fixed order, skipping only cells
already settled by exhaustion. The `hub` and `two` selectors can change the
order of later pivots when a row is removed. Their general $2q$ guarantee
still holds. The following verified counterexamples prevent extending
the stronger conclusion automatically.

| Synthetic test | Plain events | Early retirement events |
|---|---:|---:|
| Empty rows, 13 by 12, four slots | 104 | 26 |
| One adaptive label, 6 by 6, four slots | 48 | 50 |
| Two adaptive labels, 6 by 6, three slots | 100 | 104 |

Increasing the cap can also **move** boundaries. Take rows 4 through 7,
columns 8 through 11 and edges $(4,10),(5,10),(1,11),(2,11),(3,11)$.
For $K=2,3,4,5$ respectively the plain fixed-order sweep uses 26, 20, 24,
16 events. The early policy uses 24, 20, 22, 16. Width three crosses the
width-two boundary. Choosing widths $1,2,4,8,\ldots$ gives nested
partitions for a fixed column order and avoids this effect.

The Rust tests repeat the 24,576 weighted cases with early retirement and
check both ablations on 512 seeded graphs in both orientations at four
nested widths. The independent finite check runs with
`python3 -B -m bench.vldb.crj.strips.retention`. All 160,000 monotone
two-by-two tables with lengths zero through three admit nine choices of
the two boundary maps, one per row. Across 1,920,000 adjacent comparisons,
306,189 have strictly fewer rounds and none increase. Remembering exhaustion
on both rows improves on restarting both on 5,313 tables. These counts
describe the specified finite model. No workload frequency or speed claim
follows.

## Replayed execution evidence

The [receipts](../bench/results/crj-strips) contain typed answer hashes,
binary and input hashes, per-arm work and exact cuts. These are local
correctness replays with two threads, a 256 MiB operator budget, 128 MiB
cache and 60 s limit. Timing comparisons require a separate controlled
run. The trials use both embedded Rust and HTTP. Each of the 264 attempts
returned the independent typed count and passed replay.

| Receipt | Engine | Cases | Attempts | Largest work / global optimum |
|---|---|---|---:|---:|
| bounded | f5f6ebc0 | Nine families, size 13, three policies, four slots | 54 | 8 |
| unbounded | f5f6ebc0 | Nine families, size 16, five policies | 90 | 2 |
| labels | f5f6ebc0 | Common and decoy, sizes 16, 128 and 4,096, matched two-label probe | 12 | 1 |
| restart | a26b5d53 | Same grid as bounded with retirement off | 54 | 8 |
| retirement | a26b5d53 | Same grid with early retirement | 54 | 73/13 |

The two largest label products each have 16,777,216 matching cells. Their
8,192 and 16,384 events respectively attain the exact cuts. These are
special common-witness inputs. The cut on these large cases can be solved
from a matching lower bound without expanding all cells. At four slots on
size 13, even after retirement the common and inverse products still spend
146 events for a global optimum of 26 under both adaptive label policies.
These losses matter for any memory-aware routing decision.
