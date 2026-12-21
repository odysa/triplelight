# Can a shared workspace admit skewed OPTIONAL roots?

The [earlier full posting study](factor_compressed_verified.md)
found that most cold intersections declined. This follow-up varies
the reader policy, the cache size and the ability to reserve space
across indexes. Each row still asks for a derived COUNT over an
unchanged WDBench group. [Original SELECTs](factor_hdt.md) have
separate evidence and output limits.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[Per-index posting pools] --> B[Cold complete postings]
        B --> C[Ordered mandatory roots]
        B -->|decline| D[Scalar cursor]
        D --> C
    end
    subgraph After
        E[Same ordered consumer] --- F[Mandatory root source]
        F --- G[Complete postings]
        F --- H[Dense target and streamed source]
        F --- I[Streaming fence or window]
        I --- J[One local reservation]
        I --- K[One workspace charged across free pools]
        F --- L[Scalar fallback before output]
    end
```

## What a common source can change

Fix a query and a successful execution over one immutable graph.
Each supported consumer sees the same ascending mandatory roots
and multiplicities. Changing a source can remove Δ scalar probes
from the mandatory component without changing any consumer's
suffix. This statement holds for the [matched producer](factor_source.md)
and its scalar accounting convention. It makes no claim about
cache state or the order of lower-level reads. Let L be the delayed
consumer's total price and M the smaller of the direct and ordered
totals. Assume M > Δ ≥ 0. Then

```text
(L − Δ) − (M − Δ) = L − M
(L − Δ)/(M − Δ) − L/M = Δ(L − M) / [M(M − Δ)].
```

Hence the ordering and absolute gap stay fixed, while the ratio
moves farther from unity whenever Δ is positive and L differs from
M. This explains a feature of the [generated panel](factor_defer.md).
On 16,384 alternating roots the scalar and packed price vectors,
in direct, ordered, eager and delayed order, are

```text
(65,539, 65,541, 81,925, 81,922)
(32,770, 32,772, 49,156, 49,153).
```

Every entry falls by 32,769 probes. The delayed ratio grows from
1.24997 to 1.49994. The [regression check](test_factor_filter.py)
evaluates the identity by integer cross multiplication on the two
earlier scales, both phases and all four source controls. For each
scale and phase, packed access raised the ratio on nine eligible
cases, lowered it on one and preserved it on four.

## Conditional forecast from the earlier receipts

Use the [old 423 assignments](factor_compressed_verified.md).
No split measurement or independent HDT result enters this
[forecast](factor_filter_forecast.py). It uses the prior exact
shortest and longest input lengths n and m, the measured capacity
of each index, and the earlier probe ledger. The reader is forced
on two or three resolved lists. Each request opens a fresh process.
The following claims assume cold pools, no overlays, one serial
request, intact input, successful allocations within quotas and a
completed answer. They do not cover data errors or interruptions.

A full posting construction needs n ≥ 512 and m ≤ 16n.
A streaming candidate requires

```text
n ≥ 32,   m ≥ 512,   and   (n < 512 or m > 16n).
```

The two sets are disjoint. In forced fence mode a pair satisfying
the latter condition goes to the fence reader. A triple goes to
the window reader. A cold full posting fallback cannot recover
one of these candidates. Other queries retain full posting
eligibility checks and scalar fallback. In these cold executions,
the full posting fallback also runs when the retention setting
is stream. The setting affects retention after projection.

Let S = 1,048,576 bytes be one temporary workspace and let Cᵢ
be the bytes left after each pool's directory. The earlier
four capacities were 589,184, 490,880, 589,184 and 589,184.
No single pool has S free, even before occupancy. The two smallest sum
to 1,080,064 bytes, leaving 31,488 bytes beyond S. Thus a whole
loan from one other index cannot admit this cold workspace.
A split across two free pools can. More generally, the split
fallback first tries one full reservation locally, then one
whole lender. If neither succeeds, a serial greedy pass charges
exactly the smaller of the pool's free bytes and the outstanding
balance. There is no rounding or extra per-debit limit. After
visiting i eligible pools, including empty ones, the remaining
balance is max(0, S minus the sum of their free capacities).
Therefore it can finish precisely when combined permitted free
space reaches S. A failed pass returns every provisional debit.
The count of two partial charges here depends on these capacities
and empty pools. It is not a concurrency guarantee.

Let Bₓ be the earlier scalar mandatory probes and kₓ the number
of lists at one streaming candidate x. The packed producer keeps
the kₓ list counts and supplies the same roots to the consumer.
With unchanged balanced admissions, changing from forced local
fence to split fence must save the sum of Bₓ − kₓ over eligible
queries. This is an accounting identity conditional on that
execution path. Projection costs remain separate.

The [precomputed forecast](../../results/optional-filter/forecast.json)
has SHA-256 `71bee8bcab0cebe1c3feeb7fab97dd8b5eeb22a0d8a25b56b9ad8c80a9b9b5a7`.
The earlier lengths give 28 eligible pairs, one eligible triple,
13 balanced cases, two too small and three inactive. With the
64 MiB cache, forced local fence and full postings should reproduce
four accepted complete intersections. Split fence should add the
29 streaming candidates, yielding 33 acceptances, eleven declines
and three inactive cases. The sums below use the ordered consumer
and include the unchanged cases.

| Historical tier | Queries | Eligible | Local probes | Predicted savings | Predicted split probes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Typed | 26 | 14 | 842,892 | 170,422 | 672,470 |
| Blank length | 3 | 2 | 1,024,918 | 60,740 | 964,178 |
| Native length | 11 | 7 | 41,560,787 | 829,049 | 40,731,738 |
| Open | 7 | 6 | 8,572,368 | 58,192 | 8,514,176 |
| All | 47 | 29 | 52,000,965 | 1,118,403 | 50,882,562 |

The forecast predicts routes and prices individually before
aggregation. The [scorer](factor_filter_verified.py) distinguishes
incomplete observations, a changed capacity condition, a different
route and a different price. No prediction is assigned to hybrid
admission or the 256 MiB controls.

## Synthetic checks before opening the mapped graph

The [generator](factor_filter_fixture.py) defines 13 cases by
integer sets. Mandatory inputs include 31 versus 32 rows, 512
versus 8,192 and 8,193 rows, reversed argument order, an incoming
predicate, an empty intersection and three-way intersections.
At each common key i, two independent OPTIONAL groups refer to
the same predicate with distinct leaf variables. The degree is
i modulo 4, so the key contributes max(1, i modulo 4)² solutions.
Neither group binds a leaf when the degree is zero.

The [fixture report](../../results/optional-filter/fixture.json)
checks 78 requests across six local controls on the earlier worker
and 104 on the matched worker, including two split controls.
All 182 typed scalars were correct. The earlier 78 normalized
outcomes, plans, projection counters and query memory ledgers
repeated identically. Process samples were excluded from this
identity. The matched control totals follow.

| Policy | Cache setting | Accepted | Workspace declines | Probes | Projection payload bytes |
| --- | --- | ---: | ---: | ---: | ---: |
| Full | 64 or 256 MiB | 3 | 0 | 13,640 | 44,329 |
| Hybrid | 64 MiB | 8 | 4 | 11,011 | 98,224 |
| Forced fence | 64 MiB | 3 | 9 | 13,640 | 44,329 |
| Hybrid | 256 MiB or 64 MiB with split | 12 | 0 | 9,343 | 123,573 |
| Forced fence | 256 MiB or 64 MiB with split | 12 | 0 | 9,343 | 117,524 |

Both split controls restored all prior workspace declines.
Three accepted results were empty under each. One case remained
below the 32-row floor. Every split workspace used 589,184 bytes
locally and 459,392 from another pool. Lower probe totals coincided
with higher measured projection traffic. These bytes exclude the
scalar cursor path and the OPTIONAL consumer's other probes.

## Registration for the mapped WDBench graph

The [primary plan](../../results/optional-filter/schedule.json)
assigns 282 requests to the six ordinary controls in the order
shown below. The [supplement](../../results/optional-filter/split-schedule.json)
fixes a separate set of 94 requests for the two shared controls
and compares them with the already sealed primary. Keep all 47
cases and their four original registration tiers even where a
later independent answer is available. The schedule file hashes are
`030534582c3409688603d352f480b26f5f21e433cc6cff8f18785a548905dd64`
and `c7547dead7ce955cca8951503b81479ef0439ecb5c69a6e85a4f2ff03f041f52`.
Both orders were frozen before the local independent HDT run and
the separate sixteen-control OPTIONAL replay.

Use a common worker at `de2e669a73a813d9850237d33f84e4fdd2108fd9`,
built by applying the storage change `bd42fa007` to `0411bb805`.
The measured source tree is `abd61a5cf41042a37b3fbb1b85582fefb7210378`.
Hold `TL_OPTIONAL_MASS=joined`, `TL_OPTIONAL_ROOTS=packed`,
`TL_REPR_INTERSECT=packed`, `TL_PACKED_SOURCE=all` and
`TL_PACKED_LAYOUT=adaptive` fixed. Clear inherited experimental
flags on each start. Keep the standard floor and restart search.
The following names are the settings of
`TL_PACKED_TAIL`, `TL_PACKED_FILTER`, `TL_PACKED_MULTI` and
`TL_PACKED_BORROW`, respectively.

| Control | Cache MiB | Tail | Pair | Multi | Borrow |
| --- | ---: | --- | --- | --- | --- |
| full64 | 64 | full | unset | unset | unset |
| hybrid64 | 64 | full | hybrid | adaptive | unset |
| fence64 | 64 | stream | fence | window | unset |
| full256 | 256 | full | unset | unset | unset |
| hybrid256 | 256 | full | hybrid | adaptive | unset |
| fence256 | 256 | stream | fence | window | unset |
| hybrid64_split | 64 | full | hybrid | adaptive | split |
| fence64_split | 64 | stream | fence | window | split |

The hybrid reader can project a dense target or use a density
test before reading individual target frames. Forced fence bypasses
that test, subject to the same length and admission checks. Each
of these settings leaves complete posting fallback available.
Forced fence also changes retention. Compare the split effect
within each fixed policy. The larger cache changes other cache
capacities too. It is a resource control.

Within each plan, assign the same query ranks by stride equal
to the control count. Rotate the controls left by the stride
index. Complete the strided batch of each control before the
next. Run one low-priority worker at a time, one fresh process
per request, with one Rayon thread. Keep the shared OS file cache
untouched. Retain the [earlier supervisor limits](factor_compressed_verified.md)
of 128 MiB query reservations, 64 MiB private scratch monitoring,
three seconds per query, two seconds of grace, 60 seconds for
startup, 15 GiB free plus scratch and a 90-second stop margin.
Read only the pinned four-order graph. Verify every binary and
the manifest, keep all failures and unstarted requests, and
never retry or replace a measurement. If the window or free space
ends before either plan starts, record all its assignments as
unstarted without opening the store. No elapsed-time claims.

### Accounting and comparison

The [reducer](factor_filter_verified.py) checks canonical typed
scalars, the independent HDT ledger when available, prior counts,
plan completion, source identity, probe savings and all budget
reports. Each complete consumer must reproduce its earlier scalar
OPTIONAL work after removing mandatory probes. Report transitions
between posting, dense target, streamed fence, multi-list reader,
declined, inactive and unavailable outcomes. A query interruption
leaves provisional charges and observed payloads in the denominator.
A mismatch remains outside successful work comparisons.

Track the [reservation events](factor_filter_projection.py) apart
from the query ledger. A stream reservation is one 1,048,576-byte
debit. Its split event records owner and peer bytes, part count
and gross rollback. Count it once. An unsatisfied request can pay
partial reservation work, then restore the full debit before output.
Count a deferred or refused admission separately from a failed
query. The posting workspace counter includes retained and temporary
bytes for a single projection. The source fold after a successful
dense target projection is outside that reservation in this
revision. Report its count separately. The raw coalescing buffer
alone can reach 256 KiB before frame and codec scratch.
No claim of complete scratch enforcement applies to this route.

Projection payload bytes, masks, decoded rows and directory visits
cover the traced reader only. They omit scalar access, dictionary
traffic and other executor work. Sample process RSS and physical
footprint using the same Darwin watcher before, during and after
each request. Include missing observations. These sampled maxima
are lower bounds on process peaks, including the executable and
mappings. They isolate neither pool memory nor OPTIONAL state.
Report the earlier scalar comparison as a probe check only.

## Reproduction

Use [runtime probe ID builds](factor_verified.md) at the
earlier `09689f67f` and matched `de2e669a7` revisions. Keep
the same four-order loader. The [fixture](factor_filter_fixture.py)
uses fresh worker processes with one attempt per generated
request. Its normalized ledgers omit elapsed time and process
samples. A fresh rebuild may produce a different executable
digest. Preserve the recorded workers for byte-identical checks.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-filter
R=bench/results/vldb-wave75
S="$B/factor_filter_verified.py"
BASELINE=bench/results/optional-compressed-verified/report.json
nice -n 10 python3 -B "$B/factor_filter_fixture.py" "$LOADER" "$PREVIOUS" "$MATCHED" \
  "$OUT/fixture-private" "$OUT/fixture.json"
python3 -B "$B/factor_filter_forecast.py" "$CHECKOUT" "$R" "$EARLY" "$BASELINE" "$OUT/forecast.json"
python3 -B "$S" register "$CHECKOUT" "$R" "$OUT/schedule.json"
python3 -B "$S" register "$CHECKOUT" "$R" "$OUT/split-schedule.json" --split
for name in forecast schedule split-schedule
do
  cmp "$P/$name.json" "$OUT/$name.json"
done
python3 -B -m unittest discover -s "$B" -p test_factor_filter.py
```

Use an allocated UTC window, fresh output names and the same
[read-only graph](factor_compressed_verified.md). Keep the
independent HDT and earlier worker archives out of both capture
calls. Reduce after closing the last native worker.

```sh
nice -n 10 python3 -B "$S" capture "$CHECKOUT" "$R" "$OUT/schedule.json" \
  --private "$OUT/private" --worker "$MATCHED" --store "$STORE" --stop "$STOP"
nice -n 10 python3 -B "$S" capture "$CHECKOUT" "$R" "$OUT/split-schedule.json" \
  --private "$OUT/split-private" --worker "$MATCHED" --store "$STORE" --stop "$STOP" --split
python3 -B "$S" reduce "$CHECKOUT" "$R" "$OUT/report.json" \
  --private "$OUT/private" --prior "$EARLY" --comparison "$BASELINE" --hdt "$HDT"
python3 -B "$S" reduce "$CHECKOUT" "$R" "$OUT/split-report.json" \
  --private "$OUT/split-private" --prior "$EARLY" --comparison "$BASELINE" --hdt "$HDT" \
  --primary "$OUT/private" --split
```
