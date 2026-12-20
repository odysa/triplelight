# Sorted posting bounds for deferred CRJ events

This opt-in experiment lets a paired reachability join leave more than
one event unpaid on a cursor. It uses the order of the current posting
to prove that a missing interval cannot yet settle a demand. Every
returned verdict still requires observed physical evidence.

The experiment uses the [meeting certificate and event model](crj-theory.md#what-a-certificate-buys)
on a fixed request order with retained root streams. Forward and reverse
are relative to the path, so an inverse predicate swaps the physical
permutations. No new mode is selected by default or by `auto`.

| `TL_CRJ` | First event of every round | How outstanding work is handled |
|---|---|---|
| `meeting` | Both events mandatory | No outstanding work |
| `defer-forward` or `defer-reverse` | Fixed named direction | Repay before opening a new incident round |
| `fence-free-forward` or `fence-free-reverse` | Fixed named direction | Use the sorted order and a queued expansion for a single unpaid event |
| `fence-degree-forward` or `fence-degree-reverse` | Fixed named direction | Also cache a paid degree lookup when a larger interval may be skipped |

The free control means no additional degree probe. Its comparisons,
state updates and any inspection of prior discoveries still consume CPU.

```mermaid
flowchart LR
  subgraph Before
    A[Unresolved key] --> B[Pay outstanding event]
    B --> C{Physical proof?}
    C -->|no| D[Start next paired round]
    C -->|yes| E[Return]
  end
  subgraph After
    F[Unresolved key] --> G{Debt on second side?}
    G -->|no| H[Charge round and pay opener]
    G -->|yes| I{Can rule out any proof in gap?}
    I -->|yes| H
    I -->|no| J[Repay oldest event]
    J --> K{Physical proof?}
    K -->|no| G
    K -->|yes| L[Return]
    H --> M[Account for second event]
    M --> K
  end
```

## What the scheduler can skip

Write $x$ for the opener's paid length. Its physical and logical lengths
are always equal. On the other side let $y$ be paid length, $g$ the
number still owed and $Y=y+g$ the logical length. A charged round adds
one to $x$ and $Y$. Repayment increases $y$ and decreases $g$ by one.
The scheduler executes the ordinary checks first, including all old
meetings. While the key is unresolved it can begin another round only
if $g=0$ or the following test proves the key unresolved even at $(x,Y)$.

1. The delayed side is still expanding its root and has read at least
   one neighbor. Let $a$ be its last paid ID. Each remaining neighbor
   in this posting must be strictly larger than $a$.
2. The opener's root and **all** its paid positive-length discoveries
   have IDs at most $a$. This rules out a direct hit and any meeting
   with those remaining neighbors. A later posting may contain lower
   IDs again, so the bound must end before it.
3. A pending non-root discovery ensures that even an immediate list
   end cannot exhaust the search. A self-loop alone cannot provide
   this guarantee. With $g=1$, these facts already suffice.
4. Otherwise the degree-enabled policy can query the exact posting
   length $d$ once via `Probe::count`. If $Y\le d$ the gap contains
   only neighbors. With a pending non-root expansion $Y=d+1$ is also
   safe because the last event is a nonexhausting end. No test skips
   the first event of the next posting.

The [cursor](../crates/triplelight-exec/src/path/crj/search.rs) can
check the opener's maximum in constant time while it is reading its
initial posting. After that it tracks a discovery ordinal and maximum
for the current pivot. A failed comparison can stop the scan early and
subsequent tests resume at the next discovery. Using just the most
recent ID after crossing postings can miss a meeting. Interrupt checks
cover long scans and long repayment loops.

**Work bound.** If the missing interval cannot decide, the fully paid
eager pivot would also start another round. Otherwise repay one event
and retest immediately. A physical proof is also valid at the logical
coordinates by monotonicity. Induction preserves the eager logical
prefix at every demand deadline. Hence paid events are $2R-\sum_v g_v$
for $R$ eager rounds, bounded by twice the ordinary prefix optimum.
A count lookup is separate work. This proof requires exact sorted
postings and a consistent snapshot.

**Nested controls.** Fix an opening direction and compare one bit to
free, or free to degree. Induct on deadlines. Suppose the second policy
first tries to pay past the first policy's final delayed length $b$
on the current key. Then $y=b$ and $Y>b$. If no logical round remains,
the opener has reached its final length and the first policy's physical
proof already suffices. Otherwise the first policy must have crossed
these same logical coordinates with a positive gap, since it never paid
past $b$. One bit never allows this. The free control allows only a gap
of one, forcing $b=Y-1$ and exactly the same physical prefixes. The
degree variant also accepts that free exclusion. Both cases contradict
the proposed payment. Thus at each deadline the degree policy pays at
most as much as the free control, which pays at most as much as one bit.

## Space and instrumentation

The [ledger](../crates/triplelight-exec/src/path/crj/search/deferred.rs)
owns all virtual progress. A batch uses a single policy. The one-bit
policies index two bitmaps by direction. With a fixed opening only the
other side can owe work, so these same bitmaps encode gaps one and two.
Only a root that needs a count enters a separate sparse table. Each
entry holds the root ordinal, pending length and cached degree as three
32-bit values. Clamping very large degrees and saturating the end
allowance can only narrow the exclusion. Growth uses the same `Space`
reservation as ordinary cursors, including the overlap of old and new
buffers. Failure abandons the speculation before publishing any rows.

`TL_CRJ_LOG` retains `events`, `seeks`, `edges`, `counts`, `rounds`,
`deferred`, `repaid`, `peak_bytes` and the probe and scheduler timing
fields. A completed run satisfies
`events + deferred - repaid = 2 * rounds`. The two new policy families
also report the following counters.

| Counter | Meaning |
|---|---|
| `fence_free` | Rounds opened with one unpaid event ruled out by the queue |
| `fence_degree` | Rounds opened using a cached degree bound |
| `fence_counts` | Actual degree calls for this rule, included in `counts` |
| `max_lag` | Largest recorded outstanding interval on any single root |

An exclusion can delay a purchase that is later mandatory. The number
of exclusions alone is a poor estimate of saved work.

## Reproducible local checks

From the repository root, run the following with the pinned Rust toolchain.

```sh
CARGO_BUILD_JOBS=1 cargo test --locked -p triplelight-exec --lib path::crj::tests::fences -- --test-threads=1 --nocapture
CARGO_BUILD_JOBS=1 cargo test --locked -p triplelight-exec --lib path::crj::tests::all_three_node_graphs
python3 -B -m unittest discover -s bench/vldb/wdbench -p test_dispatch.py
```

The [Rust fixtures](../crates/triplelight-exec/src/path/crj/tests/fences.rs)
print rows in the order `fence,case,inverse,mode,rounds,events,edges,free,degree,counts,max_lag,peak_bytes`.
The counters come from the executor with a 1 MiB budget. Each key has a
known expected verdict. On all 512 three-vertex directed graphs a second
check compares every scheduler against transitive closure for both
orientations and nullable or positive paths. At every demand deadline
it checks work identities and monotone event, edge and seek counts
against the fixed-direction controls.

### Recorded traversal work

Each row below represents both the forward-opening case and its inverse
with endpoints swapped and reverse opening. All 36 pairs of mode and
fixture yielded equal counters across the two orientations. Counts here
are per orientation. `Counts` is the number of posting lengths requested by
the degree policy. Every event in these fixtures also required one seek.

| Fixture | Eager events | One bit | Free | Degree | Counts | Largest degree-policy gap |
|---|---:|---:|---:|---:|---:|---:|
| Ordered | 1,024 | 1,023 | 1,022 | 513 | 1 | 511 |
| Late catch-up | 1,024 | 1,024 | 1,024 | 1,024 | 1 | 511 |
| List end | 1,028 | 1,027 | 1,026 | 515 | 1 | 513 |
| Next posting | 1,030 | 1,029 | 1,029 | 1,029 | 1 | 513 |
| Blocked ordering | 1,024 | 1,023 | 1,023 | 1,023 | 0 | 1 |
| Disjoint matching | 1,024 | 512 | 512 | 512 | 0 | 1 |
| Mixed gaps | 880 | 880 | 880 | 880 | 44 | 5 |
| Late meeting | 10 | 9 | 9 | 9 | 0 | 1 |
| Self-loop only | 4 | 4 | 4 | 4 | 1 | 1 |

The ordered family has 512 empty low-ID source postings and 512
distinct high-ID predecessors of one target. Eager reads 512 reverse
edges. The one-bit and free policies read 511 and 510. The counted
policy reads one, makes one degree call and still checks all 512
forward empty ends. The free rule makes 510 exclusions but saves just
one additional event over one bit. Reversing the ID ordering blocks
the test. Appending a request from the last real predecessor forces
the entire gap to be repaid.

Two extra low-ID requests reach the list-end boundary. A third takes
the logical reverse cursor into the next posting and eliminates the
gain. The mixed case alternates 132 roots with initial bursts of one,
three or six keys and then repays them in reverse order. It makes 44
degree calls without a final event saving. The self-loop also shows a
wasted probe. These are relevant regressions for future policy tuning.

### Peak reserved bytes

The 64-bit local test records the high-water mark of the CRJ heap
reservation during evaluation and growth. It excludes stack variables,
the preconstructed fixture and process-level allocator overhead.

| Fixture | Eager | One bit | Free | Degree |
|---|---:|---:|---:|---:|
| Ordered | 59,616 | 59,624 | 59,632 | 53,664 |
| Late catch-up, list end or next posting | 119,008 | 119,016 | 119,024 | 106,912 |
| Blocked ordering | 59,616 | 59,624 | 59,624 | 59,624 |
| Disjoint matching | 79,872 | 79,904 | 79,904 | 79,904 |
| Mixed gaps | 132,096 | 130,080 | 130,112 | 131,136 |
| Late meeting | 896 | 776 | 776 | 776 |
| Self-loop only | 672 | 680 | 680 | 760 |

An earlier local prototype allocated two 32-bit fields per delayed
root ordinal. The matching peaked at 81,920 bytes for both fence modes
against 79,904 for one bit. Encoding the common cases in bitmaps removes
that 2,016-byte penalty. Sparse degree records also have a cost. Ordered
degree work now peaks at 53,664 bytes, up 88 from 53,576 in the first
prototype. The mixed fixture still uses 1,056 bytes more than one bit
with no event savings. A focused test reruns an ordered bag including
duplicate accepted rows with the exact required reservation and one
byte less. It checks retained payloads on success, unmodified input on
failure and zero remaining charges after either outcome.

These checks quantify traversal work and reservations in the Rust
executor. The in-memory test fixture copies a posting on seek, so elapsed
times on it would confound the result with fixture behavior. End-to-end
claims require real stores, explicit probe costs, matched plans and timed
HTTP and embedded trials. The optimization remains disabled by default.

## Disk experiments

The [same-boot GCP campaign](../bench/results/crj-sorted-fences) ran
[the frozen main build](https://github.com/odysa/triplelight/commit/adf1826bb29dd4ffcf7e0fd0198b901e267dfd56)
and [the fence experiment](https://github.com/odysa/triplelight/commit/564bdea57a4753131ec01925b151dfa652f1af6c).
A four-vCPU N2 high-memory machine used four Rayon threads, 128 MiB of
engine cache, a 256 MiB query limit and a ten-second timeout.
All 17,820 attempts completed, including diagnostics and warmups.
An independent graph evaluator checks typed answers and multiplicities.
The 54 held cases used two mirrored blocks with one warmup and three
timed calls per visit. OS page residency was uncontrolled.

| Direction | Policy | Events | Edges | Extra counts | Largest lag | Rust GM | HTTP GM |
|---|---|---:|---:|---:|---:|---:|---:|
| Both | Meeting | 149,682 | 75,678 | 0 | 0 | | |
| Forward | One bit | 148,959 | 75,318 | 0 | 1 | 1 | 1 |
| Forward | Free | 148,614 | 75,318 | 0 | 2 | 1.003 | 1.005 |
| Forward | Degree | 148,614 | 75,318 | 24 | 257 | 1.013 | 1.016 |
| Reverse | One bit | 148,977 | 75,330 | 0 | 1 | 1 | 1 |
| Reverse | Free | 148,974 | 75,327 | 0 | 2 | 1.036 | 0.990 |
| Reverse | Degree | 148,974 | 75,327 | 336 | 2 | 1.044 | 0.971 |

GM takes the geometric mean of one-bit time divided by treatment time
per query in the same direction. The forward saving consists entirely
of posting ends. The additional degree information saves no further
events here, even with a lag of 257. All arms also make 30 domain
counts. Reverse degree loses 43 of 54 HTTP cases against reverse
one-bit. [Per-case losses](../bench/results/crj-sorted-fences/effects.json)
and diagnostic counters remain part of the record. Small differences in
these two blocks have substantial uncertainty.

The table gives pooled timed-call milliseconds, serial calls per
summed service second and peak worker RSS in MiB. The Rust interface
returns IDs. Diagnostic emissions are excluded from the timed blocks.

| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| held | Rust | main | 0.359 | 29.962 | 326.419 | 83.9 | 24.9 |
| held | Rust | paired | 0.215 | 23.426 | 170.765 | 209.5 | 33.5 |
| held | Rust | meeting | 0.213 | 3.878 | 171.521 | 243.4 | 31.5 |
| held | Rust | defer-forward | 0.205 | 3.861 | 171.812 | 244.4 | 31.5 |
| held | Rust | fence-free-forward | 0.207 | 3.869 | 170.615 | 245.0 | 31.5 |
| held | Rust | fence-degree-forward | 0.210 | 3.843 | 171.061 | 224.3 | 31.5 |
| held | Rust | defer-reverse | 0.206 | 3.887 | 170.945 | 242.6 | 31.4 |
| held | Rust | fence-free-reverse | 0.211 | 3.824 | 170.917 | 244.9 | 31.6 |
| held | Rust | fence-degree-reverse | 0.210 | 3.848 | 170.980 | 244.9 | 31.4 |
| held | HTTP | main | 0.905 | 30.751 | 348.784 | 77.3 | 81.5 |
| held | HTTP | paired | 0.685 | 23.759 | 174.552 | 189.4 | 83.5 |
| held | HTTP | meeting | 0.682 | 5.247 | 174.476 | 215.1 | 81.0 |
| held | HTTP | defer-forward | 0.682 | 5.574 | 175.164 | 215.5 | 91.7 |
| held | HTTP | fence-free-forward | 0.687 | 5.303 | 174.391 | 215.7 | 83.7 |
| held | HTTP | fence-degree-forward | 0.682 | 5.600 | 174.640 | 216.2 | 89.7 |
| held | HTTP | defer-reverse | 0.673 | 5.593 | 173.850 | 218.5 | 91.7 |
| held | HTTP | fence-free-reverse | 0.679 | 5.244 | 174.863 | 217.1 | 83.3 |
| held | HTTP | fence-degree-reverse | 0.697 | 5.692 | 175.655 | 215.4 | 93.4 |

## Real demand

The [local embedded replay](../bench/results/crj-fences-wd) covers the
ten eligible queries on 1,253,567,798 triples. It uses the expanded
[HDT protocol](../bench/results/crj-deferred-wd/README.md). The 70
results agree with independent typed answers, 732,075 rows per arm.
Every policy charges 333,289 virtual rounds against the previously
checked meeting optimum of 409,593 prefix events.

| Policy | Paid events | Edges | Degree counts | Largest lag | Events saved vs meeting excluding 143 |
|---|---:|---:|---:|---:|---:|
| Meeting | 666,578 | 413,589 | 0 | 0 | 0 |
| One bit forward | 660,948 | 412,880 | 0 | 1 | 96 |
| Free forward | 660,934 | 412,870 | 0 | 2 | 100 |
| Degree forward | 660,928 | 412,864 | 1,949 | 39 | 100 |
| One bit reverse | 657,641 | 409,394 | 0 | 1 | 80 |
| Free reverse | 657,532 | 409,375 | 0 | 2 | 80 |
| Degree reverse | 657,528 | 409,371 | 1,426 | 6 | 80 |

The paid reverse variant adds 1,426 counts for four further events
saved. Removing the large case removes that entire advantage. The
prefix guarantee treats those counts separately. The experiment does
not support enabling either policy by default.

## Reproduction

From the repository root, replay the synthetic and real observations.

```bash
set -eo pipefail
d=bench/vldb/crj
r=bench/results/crj-sorted-fences
w=bench/results/crj-fences-wd
python3 -B "$d/replay_campaign.py" "$r" | cmp "$r/summary.json" -
python3 -B "$d/fence_effects.py" "$r" | cmp "$r/effects.json" -
python3 -B "$d/corpus_deferred.py" --fences report "$w/ledger.json" --verify "$w/report.json"
python3 -B -m unittest discover -s "$d" -p test_corpus_deferred.py
```

For fresh trials use [separate executable directories](crj-producers.md#reproduction-and-independent-validation)
at the commits above. The real capture requires the pinned upstream
source and derived disk store, an absolute path to the candidate
`wdbench-ids` binary and a fresh private directory.

```bash
bash "$d/sorted_fences.sh" "$base" "$candidate" "$scratch"
python3 -B "$d/corpus_deferred.py" --fences capture --source "$source" --store "$store" \
   --binary "$worker" --private "$private" > new-ledger.json
python3 -B "$d/corpus_deferred.py" --fences report new-ledger.json > new-report.json
```
