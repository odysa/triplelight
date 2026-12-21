# Shared POS, gap masks and the cost of frame order

Across the six crossed queries, **retaining postings on shared V6 won
all twelve warm comparisons with frozen main in both orders**.
Two of four sensitivity queries lost in both modes and both orders.
A cold sparse query read no OSP donor and still took 3.497 times as
long in Rust and 2.243 times as long over HTTP. The POS file put each
of its 42 logical frames in a separate extent.

This [capture](../bench/results/vldb-packed-same-boot/gap) extends
[the two earlier runs](packed-same-boot.md) with the
[fixed gap trial](packed-gap-trial.md). No optimization becomes a
default. These are single-client results on a controlled synthetic
1,402,467-triple graph. They give no production, billion-scale, WDBench
or competitor ranking.

## Audit and design

The third experiment began at 15:53:58 UTC on 2026-12-21. It shared
the earlier n2-highmem-4 VM, Intel Cascade Lake CPU, 32,859,684 KiB
reported memory, 50 GiB pd-ssd, Linux 7.0.0-1021-gcp boot and
[frozen main](https://github.com/odysa/triplelight/commit/520cb5ef7187cb621f71f8efd825181b8f973f03)
executables. The
[candidate](https://github.com/odysa/triplelight/commit/56d5f2d2a071756247fef8316c9167bc8484cd70)
diverged from main at `c3d6fdcd`. Its off arm and nested same-binary
ablations control for other changes. Both checkouts pin Rust 1.100.0.
Four builders, 256 MiB build memory, four Rayon threads, 6,144 MiB
store cache, 1,024 MiB query memory and a 30 s query timeout were fixed.

The original protocol compares decoded samples, measured calls and
separate diagnostics. The replay also audits all decoded rows on
byte-identical replicas, verifies the previous store identities and
computes each temporal order independently.

```mermaid
flowchart LR
    subgraph Original
        A[Raw clocks and builds] --> B[Paired estimates]
        C[Sampled frames and answers] --> B
    end
    subgraph Replay
        A --> D[Separate reversed passes]
        D --> E[Clock and interaction reversals]
        A --> F[Earlier stores and executables]
        F --> G[Match every file by SHA-256]
        G --> H[Compare all rows by permutation and rank]
        H --> I[Physical extents and ordered counterfactual]
        J[Untimed projection counters] --> I
    end
```

Each of 768 workers had zero resident **store** pages immediately
before startup, checked with `mincore` after advisory eviction. The
first call follows startup, which can warm pages. The other seven
calls use the same worker. All 6,144 timed calls and 292 diagnostics
completed and matched regenerated answers. The checker independently
enumerates typed bindings and checks arithmetic result digests. It
rejects any unsealed, failed or missing call. Both passes through the
five builds matched every recorded file in the earlier integrated run.
The published setup substitutes the same pseudonymous boot ID across
all three studies. The original digests remain in the replay scripts.
Measurements, clocks and sampled verification bytes are unchanged.

## Build and query measurements

| Build | Store bytes | Bytes/triple | Median triples/s |
|---|---:|---:|---:|
| Frozen main | 11,970,080 | 8.535 | 1,851,624 |
| V5 | 11,970,080 | 8.535 | 1,965,365 |
| Shared V5 | 11,546,665 | 8.233 | 1,757,719 |
| Independent V6 | 5,411,891 | 3.859 | 1,999,038 |
| Shared V6 | 5,326,078 | 3.798 | 1,902,002 |

Each median uses two observations. The 85,813-byte incremental saving
over independent V6 came with lower observed ingestion throughput.
The common 184,266,752-byte maximum RSS and 37,306,368-byte sampled
scratch peak cannot discriminate layouts. Peak RSS can include
inherited process memory. Sampling at 10 ms may miss short allocations.

The table reports the crossed panel only. Each arm has 12 first calls
and 84 warm calls per mode. Latencies are nearest-rank p50/p95/p99 in
ms over calls. Rates divide calls by their summed latencies. Embedded
Rust consumes numeric results, HTTP drains loopback responses. The
replay writes all arms, both panels and worker high-water marks.

| Interface and arm | Cold ms | Cold /s | Warm ms | Warm /s | Max warm HWM MiB |
|---|---:|---:|---:|---:|---:|
| IDs main | 10.545/61.407/61.407 | 69.8 | 2.090/6.436/7.217 | 316.7 | 59.0 |
| IDs independent V6 words | 2.459/3.555/3.555 | 365.8 | 0.395/0.578/1.369 | 2,437.1 | 55.5 |
| IDs independent V6 reuse | 3.050/3.743/3.743 | 349.0 | 0.088/0.190/0.234 | 9,475.5 | 53.5 |
| IDs shared V6 decoded | 7.823/9.371/9.371 | 126.4 | 3.494/6.195/6.225 | 265.4 | 55.3 |
| IDs shared V6 lane | 5.676/9.124/9.124 | 159.5 | 2.159/3.118/3.216 | 490.7 | 55.3 |
| IDs shared V6 words | 5.453/9.465/9.465 | 173.9 | 1.421/3.046/3.163 | 682.8 | 55.5 |
| IDs shared V6 reuse | 5.109/9.919/9.919 | 177.2 | 0.090/0.192/0.277 | 9,321.2 | 55.3 |
| HTTP main | 11.624/40.273/40.273 | 62.5 | 3.371/8.795/9.720 | 234.2 | 77.9 |
| HTTP independent V6 words | 4.102/30.549/30.549 | 118.1 | 1.353/3.635/4.411 | 607.9 | 78.2 |
| HTTP independent V6 reuse | 3.916/31.887/31.887 | 114.8 | 0.660/3.034/3.944 | 907.5 | 74.5 |
| HTTP shared V6 decoded | 9.638/37.792/37.792 | 71.2 | 5.251/7.398/7.983 | 196.2 | 76.5 |
| HTTP shared V6 lane | 7.093/35.655/35.655 | 81.8 | 3.634/5.004/5.443 | 304.8 | 76.4 |
| HTTP shared V6 words | 6.863/35.440/35.440 | 84.2 | 2.590/4.638/5.877 | 361.4 | 78.3 |
| HTTP shared V6 reuse | 7.055/36.904/36.904 | 85.7 | 0.637/3.040/3.850 | 942.0 | 74.1 |

The cold maximum equals p95 and p99 here. The 61.407 ms main ID call
was the first `01-dense` worker. Its reversed counterpart took 18.061
ms. Both remain in the aggregates. Two orders on one boot do not
establish general tail behavior.

## Reversals and negative findings

Among 3,008 scheduled query, interface, phase and control comparisons,
2,059 were faster both ways, 559 slower both ways and 390 changed
direction. They reuse controls, include opposing contrasts and are
dependent. Taking the median of per-turn ratios instead of dividing
two arm medians changes the sign of nine estimates. The corresponding
alternative and both original orders are retained in `turns.json`.

The sensitivity panel retained shared V6 arm had warm ID ratios of
2.105 on `20-scattered` and 1.609 on `34-eight` against main. HTTP
ratios were 1.301 and 1.200 respectively. All four lost in both orders.
Even with a fixed shared V6 file, replacing the lane reader with gap
words lost on one warm crossed query in each mode in both orders.
The crossed warm six-query totals favor gap words over lanes, and
independent V6 over shared V6 during streaming.

For the predeclared interaction `(T11/T10)/(T01/T00)`, values above
one indicate a smaller benefit from the second change, or a greater
penalty. The following are geometric means over the same six warm
queries with the count above one in parentheses.

| First change × second change | IDs | HTTP |
|---|---:|---:|
| Sharing × direct reader on V5 | 2.248 (6) | 1.441 (6) |
| Sharing × direct reader on V6 | 2.477 (5) | 1.410 (6) |
| V6 × direct reader on independent files | 0.662 (1) | 0.823 (0) |
| V6 × direct reader on shared files | 0.729 (1) | 0.805 (2) |
| Local × donor projection on shared V6 | 0.967 (3) | 1.005 (2) |

Across all eight effects, modes, cache phases and queries, 62 of 192
effects reversed around one between passes. Direct execution benefits
from coding on this workload. The incremental benefit from sharing is
much harder to establish.

## Where work went

The first diagnostic on each of the six crossed queries on shared V6
requested 6,352 frames in total. Their POS and other local payloads
totaled 414,396 bytes and 1,792 references requested 313,216 donor
bytes. Matched logical demand stayed fixed when switching the enabled
reader. The panel sums below are logical delivery counts, excluding
speculative work and other scratch.

| Reader | Delivered triple bytes | Delivered lane bytes | Local gap rows sent to words |
|---|---:|---:|---:|
| Decoded | 61,035,480 | 0 | 0 |
| Local projection | 33,154,008 | 9,293,824 | 0 |
| Donor projection | 28,079,064 | 3,661,824 | 0 |
| Both projections | 197,592 | 12,955,648 | 0 |
| Both with words | 197,592 | 3,739,648 | 1,152,000 |

Retaining the last arm charged 452,940 posting bytes across six
separate workers. Their second calls had 15 hits and zero frame
requests in these counters. Posting bytes are cumulative charges
across runs and exclude other worker memory.

## Why a query with no references lost

The [physical audit](../bench/vldb/packed_study/gap_geometry.py) is
post hoc. For `16-sparse-pair`, the strides 47 and 53 yield the
unique 5,578- and 4,947-row POS prefixes. The two V6 layouts request
42 identical-length logical frames totaling 9,488 bytes and no
donors. Their placement differs. The
[reader](https://github.com/odysa/triplelight/blob/56d5f2d2a071756247fef8316c9167bc8484cd70/crates/triplelight-storage/src/disk_index/reader.rs)
coalesces adjacent offsets up to 256 KiB. Independent V6 needs two
such extents. The shared file needs 42. The corresponding page counts
are four and 42 unique 4 KiB pages summed separately over prefixes.

In both temporal orders and both interfaces, startup-inclusive
physical process reads were 1,019,904 versus 1,159,168 bytes for
independent versus shared V6 with reuse. The IDs calls took 1.618
and 1.575 ms versus 8.982 and 9.919 ms. These observations are
consistent with a locality penalty. They cannot isolate file placement
from other layout differences.

Across one separate scan per POS prefix of at least 512 rows, the
same model predicts the following. The 11 prefixes include boundary
frames repeatedly where ranges overlap. The ordered counterfactual
keeps every chosen reference, frame size and donor offset. It
reorders POS payloads by logical rank only.

| V6 layout | POS bytes | POS extents | POS pages | Donor requests | Donor bytes |
|---|---:|---:|---:|---:|---:|
| Independent | 407,228 | 11 | 110 | 0 | 0 |
| Shared as built | 342,102 | 4,002 | 564 | 1,280 | 186,368 |
| Shared ordered, modeled | 342,102 | 11 | 94 | 1,280 | 186,368 |

Each reference pays for its complete donor interval. The model
excludes directory access, prefix discovery, retries, caching,
readahead and other startup reads. It estimates primary stream
extents before those effects. No rearranged file was timed in this
study. The 65,126 POS bytes saved on these scans are less than the
added donor bytes even with ideal primary ordering. A future builder
should measure the two costs separately.

## Reproduce

```sh
p=bench/vldb/packed_study
archive=bench/results/vldb-packed-same-boot
python3 -B "$p/gap_release.py" "$archive" --details "$NEW_RESULTS"
python3 -B -m unittest discover -s "$p"
```

For a physical recheck, build the exact source pins above and run the
[trial recipe](packed-gap-trial.md#reproduction) on disposable paths.
Use `--replica "$WORK"` in the first command with a fresh details
directory. It requires SHA-256 equality for every file before and
after the independent decoder visits all logical ranks of all four
permutations and all five layouts. A replay without those stores
verifies the recorded audit digest and recalculates all locality
estimates. The raw timing capture is separate from that offline audit.
