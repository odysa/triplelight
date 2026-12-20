# Bounded cursor residency for factorized Competitive Reachability Joins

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
