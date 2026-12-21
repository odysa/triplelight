# Overlaying independent references and index witnesses

The [first audit](README.md) starts from the published Table 4 references,
mapped Jena thresholds and 47 independent OPTIONAL counts. Additional public
archives answer two questions. How often is a memory refusal already blocked
by the row limit? Which small answers did later plans actually deliver?

```mermaid
flowchart LR
    subgraph Before
        A[Reference sizes] --> B[832 independent exclusions]
        C[Prefix proof ledger] --> D[411 of 752 refusals]
    end
    subgraph After
        E[Original 2658 assignments] --> F[Independent sizes and thresholds]
        G[Earlier HDT checks] --> F
        H[Refusal and control probes] --> I[Subtract known overlaps]
        F --> I
        I --> J[One reason per query]
        J --> K[Retain each original status and clock]
        J --> L[Check later small bags in separate schedules]
    end
```

A [follow-up using path syntax](identity.md) independently certifies 16 more of
the same row exclusions, preserving this combined total.

## Row exclusions

The [union](../../../bench/results/wd-output-limits/union.json) keeps the
original 2,658 entries. Each assignment contributes to the first sufficient
source in the table. A conflicting pair of facts gives no exclusion.
All controls and overlapping counts were consistent. These ceilings use the
100,000-row limit. A byte cap, a query memory cap and a timeout can exclude
additional results.

| Source added in order | Further exclusions | Total over cap | Delivery ceiling |
|---|---:|---:|---:|
| Earlier audit | 832 | 832 | 1,826 |
| Additional independent path counts | 4 | 836 | 1,822 |
| Snapshot witnesses on joint memory refusals | 160 | 996 | 1,662 |
| Snapshot witnesses on measured BGP controls | 2 | 998 | 1,660 |

The [public threshold replay](bridge.py) needs only the common row threshold
for the 18 large OPTIONALs. Exact private counts for these cases play no
role. The [earlier HDT controls](../../../bench/vldb/crj/corpus_memory.py)
add four large counts and a 39,251-row answer with blank terms. Five more
controls confirm existing sizes. The full comparison rule additionally
excludes **29** independently witnessed under-cap answers containing blank
terms. This gives a ceiling of **1,793** from independent sources alone
and **1,631** including snapshot arithmetic. Each frozen job still scores
1,211 typed answers.

The [earlier probe](../../crj-corpus-memory.md) used the same mapped disk
snapshot as the engine. Its public verifier rechecks 752 refusal certificates,
588 additional BGP controls, the common graph identity and all recorded
overlaps. Inferring that the stored replies came from the graph relies on
that archive. A fresh physical verification needs the private inputs.
The 411 earlier refusal exclusions overlap 247 of the first 832 and include
the four additional independent overflows. Among the 588 controls, 96 exact
products exceed the cap and 94 of them were already excluded. The two new
controls had a complete recorded size. The archived prefix arithmetic on
those two also establishes a strict overflow without trusting the reported
worker length.

Of the 413 remaining unresolved sizes, both ID jobs report lengths for
174, including 157 above the row cap. These are conditional on that worker.
They add zero exclusions to the table. An incomplete HTTP body supplies no
completed size. An independent row threshold alone cannot verify an exact
worker count.

## Which refusals can change the number of comparable answers?

| Archived job | Memory refusals | Excluded by rows | Under cap with blanks | Small ordinary answer | Unresolved | Refusal wall s on excluded / all |
|---|---:|---:|---:|---:|---:|---:|
| Base IDs | 751 | 507 | 1 | 7 | 236 | 704.380 / 862.815 |
| Base HTTP | 752 | 508 | 1 | 7 | 236 | 635.041 / 776.471 |
| Meeting IDs | 752 | 508 | 1 | 7 | 236 | 685.755 / 833.676 |
| Meeting HTTP | 752 | 508 | 1 | 7 | 236 | 629.647 / 767.906 |

Each meeting job has 348 independently over-cap refusals in this cut.
Snapshot arithmetic adds 160. One of those cases timed out in base IDs.
The clocks are historical request intervals grouped by first recorded
failure. A quicker refusal can save wall time while leaving coverage
unchanged. The unions make no prediction about such savings.

### Separate witnesses for seven ordinary bags

The [recovery audit](../../../bench/results/wd-output-limits/recoveries.json)
selects **all** cases with a memory refusal and an ordinary independent
answer of at most 100,000 rows in each of the four jobs. The four selections
are identical. Six questions have later matching bags under 60 s, 100,000
rows, 32 MiB of output and 1 GiB of query memory. One more has a match under
wider delivery and time limits. These are **different** builds, worker
settings and schedules. No single configuration is shown to recover all
seven. The ID-only unary experiment gives no HTTP result.

| Target | Rows | Later evidence |
|---|---:|---|
| `multiple_bgps/171` | 0 | [Disjoint supports](../../crj-disjoint-star.md) verified empty on IDs and HTTP, with both disabled workers refusing |
| `c2rpqs/6`, `c2rpqs/152`, `c2rpqs/273` | 0, 0, 1,445 | [Integrated producer](../../crj-corpus-extensions-results.md) verified each four times per interface |
| `paths/201` | 92 | Same integrated trial, four matches per interface |
| `c2rpqs/464` | 15,953 | [Unary path factor](../../../bench/vldb/crj/unary_factors.md) matched twice on IDs, point alone timed out once |
| `c2rpqs/217` | 183 | [Bridge](../../crj-corpus-v3-results.md) matched four times per interface with each of three policies under wider limits |

The wider bridge schedule allows 1,000,000 rows, 512 MiB and 180 seconds.
Query memory stays at 1 GiB. Neither the short observed runs nor the 183-row
bag establish a success under the standard policy. All three other policies
hit the memory limit on every bridge attempt. The earlier integrated trial
also refused this case four times per interface.

The audit checks all 480 slots of the completed integrated timing schedules
and all 48 slots of the separate bridge timing schedules. Every successful
bag must match its independent digest, including successes outside the seven.
It also validates the original eight disjoint controls and 38 unary trials.
The earlier [interrupted HTTP prefix](../../crj-corpus-extensions.md#interrupted-http-schedule)
remains a separate incomplete receipt. The recovery witnesses supply no
paired performance comparison.

## Replay

From the repository root, use the [pinned query checkout](README.md#replay).
These checks require no graph or private worker files. The unit tests
and the recovery command also work without the query checkout.

```sh
P=bench/results/wd-output-limits
OUT=$(mktemp -d)
python3 -B -m unittest docs.vldb.output_limits.test_archived docs.vldb.output_limits.test_limits
python3 -B -m docs.vldb.output_limits.recoveries "$OUT/recoveries.json"
cmp "$P/recoveries.json" "$OUT/recoveries.json"
python3 -B -m docs.vldb.output_limits.union "$CHECKOUT" "$OUT/union.json"
cmp "$P/union.json" "$OUT/union.json"
```
