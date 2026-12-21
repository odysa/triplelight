# Aligned grants reach one vector per span on six POS controls

The [aligned page policies](pos-dyadic-protocol.md) both used
1,084 writer requests and 20,321,102 logical copy bytes on the
development panel. These are the fewest requests possible **for
the same fixed sequence of paired runs** and the copy volume of
the earlier [vector writer](pos-vector-results.md). The elapsed
times vary sharply. Neither a speedup nor a general no-split
property follows. The default writer remains unchanged.

```mermaid
flowchart LR
  subgraph Before
    B[Continuation needs one page] --> C[Free-list head]
    C --> D[Coalesce adjacent labels on write]
  end
  subgraph After
    P[Same grant and eviction counts] --> A{Tail successor free}
    A -->|Yes| T[Immediate successor]
    A -->|No| M[Four available-width masks]
    M --> E[Claim only the aligned start]
    T --> V[Same bounded vector writer]
    E --> V
    V --> F[Return pages after success]
  end
```

## Physical costs

The control panel uses one feature-enabled binary with the same
six immutable snapshots and four price settings as before. All
192 attempts including 24 vetoes are in the
[raw control stream](../bench/results/vldb-pos-dyadic-v1/controls.jsonl.gz).
The 168 files match the earlier SHA-256 and byte counts. All 21
admitted cases per arm emitted a combined 20,381,604 bytes.

| Arm | Total requests | Vector submissions | Views | Largest span in views | Logical copies in bytes | Peak worker RSS in bytes |
|---|---:|---:|---:|---:|---:|---:|
| Equal slots | 2,112 | — | — | — | 22,366,630 | 5,734,400 |
| Gathered pool | 1,084 | — | — | — | 59,576,142 | 5,816,320 |
| Pages | 1,467 | 1,281 | 40,141 | 464 | 20,321,102 | 5,881,856 |
| Adjacent | 1,347 | 1,161 | 32,602 | 464 | 20,321,102 | 5,898,240 |
| Preserve | 1,299 | 1,113 | 28,983 | 271 | 20,321,102 | 5,832,704 |
| First | 1,238 | 1,052 | 24,106 | 180 | 20,321,102 | 5,865,472 |
| Dyadic | 1,084 | 898 | 7,967 | 58 | 20,321,102 | 5,865,472 |
| Deferred | 1,084 | 898 | 8,265 | 55 | 20,321,102 | 5,718,016 |

Each pooled arm has 40,141 page grants, 449 buffered runs and
72 direct runs. Each run has separate body and directory requests.
Totals include the additional 42 header and footer requests.
The 64-view limit required no splits with either aligned policy.
Average submitted data per vector rose from 18,258 bytes in
preserve to 22,629 in both. All vector modes wrote the other
60,502 bytes directly, including the headers and footers.
None observed a short write, interruption or scalar fallback.

Both aligned modes take fewer requests than equal slots in 17 cases,
tie three, and regress on inline citations with 10 requests vs 8.
The equal-slot buffer fits that one ascending chain into three
runs instead of four. The pooled arms reserve 8 KiB for state
and round the two streams separately to page boundaries. Measured
metadata totals 8,168 bytes including the timing fields and
1,024-byte vector scratch. The 78-byte allocation map occupies
idle gather state. The controller uses 2,016 bytes including 96
intervals of 20 bytes. This accounts for application buffers only.
Worker RSS also reflects runtime, allocator and other engine memory.

## Repeated timing diagnostics

Six more panels ran each permutation of preserve, dyadic and
deferred. They produced 378 identical files and 54 expected vetoes.
The [complete capture](../bench/results/vldb-pos-dyadic-v1/)
therefore covers 624 attempts with 546 outputs. The three modes
occur twice in each position per case. Inputs and boot were fixed,
on a shared Darwin ARM64 host without cache or scheduler controls.
Each measured sum covers 21 independent worker processes and
excludes vetoed plans.

| Arm | Issue time range in ms | Median issue ms | Median span emission ms | Median summed worker wall ms |
|---|---:|---:|---:|---:|
| Preserve | 18.540–205.797 | 70.043 | 70.698 | 1,783.913 |
| Dyadic | 16.953–291.436 | 70.462 | 70.824 | 1,785.127 |
| Deferred | 15.986–154.852 | 69.051 | 69.467 | 1,721.586 |

`TL_POS_VECTOR_TIMING=1` adds monotonic clocks around individual
vector requests and any scalar fallback within a vector call.
Span emission includes building views and issuing those requests.
Both exclude allocation during appends, direct requests and page
return. Worker wall includes process startup, inputs, planning,
output and verification. The clocks add overhead, including more
timer calls on policies with more submissions.

The [paired diagnostic](../bench/results/vldb-pos-dyadic-v1/issue-clocks.json)
retains every graph and price ratio. Each cell compares the two
six-run medians. Dyadic has a lower issue median in 16 cells and
a higher one in five, up to 1.27 times preserve on inline SP².
Deferred is lower in 14 and higher in seven, up to 3.38 times
preserve on compact with unpriced sharing. For worker wall,
the worst ratios are 1.20 on unpriced compact and 1.26 on
unpriced ontology, respectively.

All odd panels have summed issue times above 112 ms in **every**
mode. Every even panel is below 29 ms. In the first panel a
single synthetic V5 light-sharing worker accounts for 169.19 ms
of 291.44 ms in dyadic. The three largest cases together account
for 89.9% of that arm's time. This shared variation and concentration
preclude attributing timing differences to the allocator. Request
and copy counts are the primary outcomes.

## Adversaries and pilot results

[The proof and adversarial cases](pos-dyadic-proof.md) explain
why a view can start after a physically fragmented grant even with
no eviction. In the 96 one-frame prefix schedules dyadic needs
extra requests in 85 cases. Deferring aligned allocation avoids
all such splits there. With two-frame prefixes dyadic needs extra
requests in 83 cases and deferred in 67. The first-free policy
never needs a split in either synthetic family, although it has
154 extra submissions on the physical development controls.

The [offline pilot log](../bench/results/vldb-pos-dyadic-v1/pilots.txt)
preserves all 56 design probes. In the first 32 rows the fields
are policy, preferred alignment width, total requests, total views,
narrower-than-preferred choices, longest span and number of cases
with a split. `basic` descends through all smaller powers of two.
`plain` jumps directly to single pages. `head-tail` places directory
grants at the high end. `nearest` searches from the preceding page
and wraps. At width 8, jumping straight to single pages costs
1,143 requests. Width 4 with all smaller levels costs 1,086.
Several larger widths also reach 1,084.

In the final 24 rows the fields are ramp flag, delay in pages,
requests, views, largest span, split cases and largest span
under the one-frame stalled-prefix sweep. During the delay
use first free, or if the ramp is enabled the largest power
of two at most the new span length, capped at 8. The probe
changes the preferred width only on a miss. The longest delay
of 64 with no ramp produces 1,181 requests. All pilots used
the same development schedules.

## Reproduction

Follow the [feature build procedure](pos-vector-results.md#reproduction)
using source [1982b635](https://github.com/odysa/triplelight/commit/1982b6354efd2da7bc51def29515bc2103e82898)
and the same frozen physical snapshots. Run the driver from
[a2f7ae01](https://github.com/odysa/triplelight/commit/a2f7ae010f2f721a3880b56603a9e16d626e1aee).
Use new scratch and output directories, leaving space for the
retained output files, approximately 507 MiB here. Run the
remaining checks at the evidence revision.

```sh
P=bench/vldb/packed_study
python3 -B "$P/dyadic_trial.py" "$RELEASE" "$STORES" "$SCRATCH" "$OUTPUT"
python3 -B "$P/check_dyadic.py" "$OUTPUT" --details "$DETAILS"
python3 -B "$P/check_dyadic.py" bench/results/vldb-pos-dyadic-v1
python3 -B "$P/dyadic_probes.py" | diff bench/results/vldb-pos-dyadic-v1/pilots.txt -
python3 -B -m unittest discover -s "$P" -p test_dyadic.py
TL_POS_VECTOR=dyadic cargo test --locked -p triplelight-storage \
  --features pos-vectored --lib disk_index::transpose::stream::schedule::pool::
```

The [independent replay](../bench/vldb/packed_study/check_dyadic.py)
reconstructs page labels, span boundaries, request counts, output
bytes and longest spans from physical controls. The
[certificate](../bench/results/vldb-pos-dyadic-v1/certificate.json.gz)
also records SHA-256 for each uncompressed panel. For an external
build select the same existing pool and feature flags, then set
`TL_POS_VECTOR=first`, `dyadic` or `deferred`. The controls and
the old logical-run selector stay available. No result here
establishes full-store ingestion throughput or query latency.
