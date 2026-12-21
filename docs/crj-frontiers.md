# Which work can a CRJ frontier avoid?

This experiment crosses two producers of ordered adjacency events with seven
consumers. It keeps ordinary SPARQL execution and the CRJ default unchanged.
All changes require opt-in flags. A physical optimization must preserve every
ordered demand, positive and negative edge test, proof and exhaustion event.

## Architecture

Before this experiment the meeting policy could use a retained decoded or
packed frame for membership. Each discovered value also occupied a slot in
a hash directory keyed by a root ordinal and a term ID.

```mermaid
flowchart LR
  subgraph Before
    A[Decoded or packed probe] --> B[Ordered event]
    B --> C[Arrival vector and linked queues]
    B --> D[Hash every discovery]
    D --> E[Point or meeting checks]
    A --> E
  end
  subgraph After
    F[Same probe] --> G[Same ordered event]
    G --> H[One insertion-ordered vector]
    H --> I[Sorted initial interval]
    H --> J[Hash only the tail]
    G --> K[Endpoint and rank certificates]
    K -->|unresolved| L[Frame or arrival lookup]
    I --> L
    J --> L
  end
```

One process selects `TL_CRJ=meeting` and `TL_CRJ_FRAME=meeting` or `carry`.
The first advances within decoded frames. The second additionally allows
packed-lane reads when the previous fence and the new high fence certify a
continuation of the current posting. `TL_CRJ_FRONTIER` selects a consumer.

| Consumer | Initial interval | Endpoint checks | Rank prediction | Retry after refused doubling |
|---|---|---|---|---|
| unset | | | | |
| `ordered` | yes | | | |
| `bracket` | | yes | | |
| `both` | yes | yes | | |
| `rank` | yes | yes | yes | |
| `limited` | yes | yes | | yes |
| `adaptive` | yes | yes | yes | yes |

The first four cells form a 2×2 test of directory omission and endpoint
checks. The last four, including `both`, form a second 2×2 test of rank
prediction and allocation policy. Both blocks cross the same two producers.
A third physical policy, `frame-control`, always seeks and supplies the
ordered identity. `main` and `disabled` run ordinary execution.

## Invariants and limits

**Stable ordinals.** Each side keeps one append-only vector of discoveries.
Let `r` be the length of the initial interval of strictly increasing
`(root ordinal, term ID)` keys. A new key above the last key extends that
interval only while every record belongs to it. A duplicate leaves the
boundary unchanged. The first new out-of-order key seals the boundary.
Every later new key receives a slot pointing into the same vector.
Inductively, the keys in the two disjoint regions form the exact set of
discoveries. Binary search in the first and ordinary hash lookup in the
second recover the same unique ordinal as a fully indexed execution. Queue
links, witness order and already stored marks therefore stay valid. A clear
or recycle invalidates the entire directory together.

For `n` arrivals the slot table indexes `h = n − r` records. With no reuse,
it has zero slots at `h = 0`, otherwise the least power of two at least eight
with load at most three quarters. A slot is four bytes. In this experiment
each discovery still occupies a 16-byte record plus spare vector capacity.
An ordered lookup may cost logarithmic time even when the hash alternative
would have returned in a few probes. A root switch can truncate the interval
near its beginning.

**Point certificates.** While a root is still expanding its first posting,
the distinct positive-length arrivals are a strictly increasing prefix
`a[0] … a[m−1]`, even if other roots interrupted the expansion. The existing
upper bound answers keys at or above the last value. The minimum supplies
the symmetric lower bound. Strict integer growth implies all interior IDs
are present if `a[m−1] − a[0] = m − 1`. The previous global record supplies
a final gap only if it belongs to this same root. The seed is never counted
as an arrival unless the graph actually contains a return edge.

When global ordinals for the root span exactly `m` records, none belongs
to a foreign root. For an unresolved interior key `x`, predict

```text
j = floor((x − a[0]) × (m − 1) / (a[m−1] − a[0]))
```

The prediction satisfies `0 ≤ j < m−1`. An exact match proves membership.
Otherwise inspect its neighbor in the direction of the key. A lower
neighbor exists when `x < a[j]` because `x > a[0]`. A match or a strict
bracket proves presence or absence respectively. If multiplication would
overflow, the ordinals are interrupted or the neighboring values do not
settle the point, use the existing frame or exact directory. Any distribution
of IDs is safe. Interpolation provides no distribution-free hit guarantee.

**Allocation.** The regular policy reserves the old and full doubled
record buffer together before allocation. On a refused charge only, the
limited policy tries the old buffer plus a replacement of
`ceil(3 × old / 2)` records. A second refusal or an allocation failure
abandons the entire speculative batch with its original input intact.
The growth factor of at least 1.5 preserves amortized constant copying
work. Hash slots retain their power-of-two growth. Peak charge is for
tracked query allocations, including both buffers during growth and
incremental packed probe bytes. It excludes process RSS, fixed stack
metadata and OS caches.

The two older sink tests and a later conditional-cut regression test
exposed the same false assumption about rollback. They
required refusal at one byte below the unconstrained peak. With adaptive
growth both queries finished there. The boundary test now retries at one
byte below each lower successful peak until the next attempt declines.
It checks the full result, retained input on refusal, and zero outstanding
charges after every attempt. Each step reduces the integer budget, so
the test terminates without assuming completion is monotone in the cap.
It repeats the final adjacent budgets through the replay path and
still requires immediate refusal under fixed growth. The first composed
run under packed carry and adaptive growth failed the conditional-cut
assertion in one of 66 CRJ tests. The corrected check runs all six rules
in both directions, both posting widths and both truth cases.

No policy changes the number or order of logical search events on a
completed traversal. This preserves the underlying event-count comparison
to a fixed-stream oracle. It establishes no CPU-time, cache-miss or
whole-query competitive bound. Slot omission, interpolation search and
geometric growth are established techniques. This analysis makes no claim
of a new covering theorem.

## Local evidence

The shared-host controls below establish correctness, work and charged
memory. They do not establish latency gains. The first pilot
`4954da38` retained 1,386 Rust attempts including 83 memory-limit outcomes
and 46 successful answers through fallback. The revised experiment
`3e6ca8ed` retained 4,284 attempts across embedded Rust and HTTP. Of these,
4,050 produced the independent typed answer, including 140 through fallback.
The remaining 234 hit memory limits. Both interfaces agree on every status,
answer and non-timing execution counter. All 3,446 completed instrumented
traversals match the full-budget control's chronological digest, including
cases whose low-budget control failed.

Both producers used 63 cases from two generated graphs. The original
`frames` split has 177,152 triples and 36 requests. The `frontiers` split
has 341,129 triples and 27 requests, including root interruptions, unequal
advancement rates, permuted descendants, repeated witnesses, cycles and
a power-of-two capacity transition. Each graph is built once with the
earlier binary. An independent one-sided closure computes the expected
typed bag. Generated IDs and the lexical layout make these controlled
stress tests. They do not model workload prevalence.

For one interface, one decoded producer and a 32 MiB query limit, the
63 completed traversals yield these totals. The final column sums the
individual charged peaks and has no interpretation as concurrent memory.

| Consumer | Sorted records | Hash slots | In-frame point checks | Sum of peaks in bytes |
|---|---:|---:|---:|---:|
| unset | 0 | 1,669,120 | 54,734 | 35,677,920 |
| ordered | 799,560 | 186,488 | 54,734 | 29,980,864 |
| bracket | 0 | 1,669,120 | 782 | 35,677,920 |
| both | 799,560 | 186,488 | 782 | 29,980,864 |
| adaptive | 799,560 | 186,488 | 0 | 29,980,864 |

Of 894,438 discoveries, the initial interval contains 89.4%. The existing
upper bound answers 302,259 of 625,516 first-posting questions. The added
endpoint checks settle 291,778. The predictor settles the remaining
31,479 in these fixtures, including only three positive answers. Adversarial
arithmetic and interrupted prefixes in unit tests require fallback. A bad
prediction must never imply absence.

At 1 MiB the following per-interface counts hold for both producers.

| Consumer | Completed CRJ | Ordinary fallback succeeded | Memory limit |
|---|---:|---:|---:|
| unset or bracket | 50 | 6 | 7 |
| ordered, both or rank | 52 | 4 | 7 |
| limited or adaptive | 54 | 4 | 5 |

The ordered directory recovers the two largest star/chain cases from
fallback. In the first pilot, a single late arrival in `span-miss-16384`
and `woven-miss-16384` required 1,049,960 bytes under the full budget,
1,384 bytes beyond the smaller limit. Under pressure, retrying the charge
finishes both with 918,888 bytes on the decoded producer. The largest
inverse, nullable, scrambled-tail, scrambled-cycle and lagging-miss cases
still fail. `span-mixed` and three resumed-root controls still use fallback.

### Four bounded WDBench-derived checks

Each derived query changes only the outer projection to `COUNT(*)`. All
60 scalars from 15 configurations agree with the independent HDT answer
cardinalities and their within-query chronological hashes agree. The
original result bags were not streamed or compared here. These four
requests on the billion-triple store carry no corpus-wide performance
claim. The table shows the decoded adaptive consumer.

| c2rpqs ID | Count | Sorted / total discoveries | Rank discharges / tries | Remaining frame checks |
|---|---:|---:|---:|---:|
| 124 | 0 | 6 / 482 | 3 / 3 | 0 |
| 127 | 10 | 8 / 773 | 4 / 4 | 0 |
| 234 | 9 | 66 / 242 | 3 / 18 | 15 |
| 143 | 709,993 | 4 / 347,893 | 2,156 / 11,402 | 7,011 |

**Negative result.** None of the four loses any slot capacity. On 143,
the decoded peak remains 1,007,439,464 bytes. A global ordered interval
does little for a sequence of many interrupted roots. The endpoint and
rank certificates reduce in-frame point checks from 16,483 to 7,011,
while 9,246 attempted predictions fail to settle the point. The cost of
these additional checks could outweigh any saved searches. Do not promote
the optimization based on these receipts.

## Replay

```sh
root=bench/results/crj-frontiers
python3 -B bench/vldb/crj/frontier_ledger.py "$root" > /tmp/frontier-replay.json
cmp "$root/review.json" /tmp/frontier-replay.json
python3 -B -m unittest discover -s bench/vldb/crj -p test_frame_metrics.py
python3 -B -m unittest discover -s bench/vldb/crj/workloads -p test_frames.py
TL_CRJ_FRAME=carry TL_CRJ_FRONTIER=adaptive cargo test --locked -p triplelight-exec --lib path::crj::
```

Pass `--source PATH` to the ledger to recheck all four projection changes
against a local WDBench checkout. To capture another bounded scalar record,
use `bench/vldb/crj/reference/frame_probe.py STORE SOURCE BINARY OUTPUT
--policy meeting --frontier adaptive --verify-order`. Each worker uses
one Rayon thread, a 128 MiB cache and a 1,024 MiB query budget.

To reproduce the mirrored Linux protocol, extract `bench/vldb` from
`3e6ca8ed` into an empty directory. Run `bash bench/vldb/crj/frame_trial.sh
MAIN_BIN_DIR CANDIDATE_BIN_DIR frontiers`. Each binary directory must contain
`triplelight` with server support and the `wdbench-ids` spool worker.
Use a dedicated host and keep the boot, worker hashes, verified stores,
all attempts and rejected requests. Diagnostics and timings are separate.
The 1 MiB pass is diagnostic only. The 32 MiB timed pass uses two mirrored
blocks and one warmup followed by three measured attempts per worker.
