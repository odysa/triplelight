# Where closed-path compression pays

The experiment separates [rank width](crj-packed-ranks.md) from
[component grouping, contiguous-target proofs and regularity](crj-compressed-counts.md).
Only the `packed` arm narrows ranks. Only the `compressed` arm combines
both proofs. See [the path semantics and independent oracle](crj-closed.md).
All six kernels are experimental.

## Execution structure

```mermaid
flowchart LR
  subgraph Before
    N[Native ranks] --> G[All cyclic edges] --> R[Rolling sparse count]
  end
  subgraph After
    C[Candidate set] -->|Packed or native| S[Cyclic components]
    S -->|Global| A[All edges] --> H[Rolling count]
    S -->|Grouped| B[One component]
    B --> D{Common internal degree}
    D -->|Proved| M[Checked power]
    D -->|Unknown or disabled| E[Intervals or sparse rows]
    E --> F[Local rolling count]
    M --> T[Checked sum]
    F --> T
  end
```

## Pinned comparison

The reference `ba0afc6d0c06bd557ffbf938bdae2577c78739ef` built and
verified each store. The kernel comparisons all use one candidate,
`b50673a846ca0f195b1ecc4296b033d498217fb6`. The release binaries ran
on a single GCP n2-highmem-4 boot with four worker threads, a 128 MiB
cache and statistics disabled. Each query had a 128 MiB budget and
8 s timeout except under pressure (16 MiB, 5 s). Every interface had
a separate diagnostic pass. Ordinary timings used two rotated mirrored
blocks, a warm-up and three measured repetitions per worker. Pressure
used one mirrored block and one call per order without warming. A fresh
worker can inherit warm file pages. This is a synthetic comparison.
It does not establish a cold-cache, ingestion or general WDBench win.

Of **23,508 calls**, 23,268 matched independently generated typed
answers. The remaining 240 hit the memory limit under pressure.
Per interface, the reference and disabled control each failed all
16 cases, the component enumerator failed eight and all six count
kernels completed all 16. Each failure is retained in both phases.

## Results and regressions

Each ratio divides the first kernel's latency by the second's. A case
uses the median of its within-block medians, then each case has equal
weight in the geometric mean. Entries show Rust and HTTP respectively.
The [effects file](../bench/results/crj-packing/effects.json) gives
every loss, diagnostic work and comparison, including the small and
pressure cases. The [summary](../bench/results/crj-packing/summary.json)
retains per-case timings and all outcomes.

| Change | Small (42) | Dense (36) | Sparse (12) | Pressure (16) |
|---|---:|---:|---:|---:|
| Count to packed | 0.868 / 0.981 | 1.002 / 0.991 | 1.020 / 0.997 | 0.989 / 1.022 |
| Count to grouped | 0.835 / 0.989 | 0.971 / 0.969 | 1.283 / 1.261 | 0.961 / 0.983 |
| Grouped to interval | 0.914 / 0.981 | 1.256 / 1.217 | 0.980 / 0.974 | 1.234 / 1.224 |
| Grouped to regular | 1.047 / 1.022 | 1.096 / 1.099 | 1.001 / 0.989 | 1.135 / 1.128 |
| Count to compressed | 0.859 / 0.990 | 1.314 / 1.273 | 1.255 / 1.223 | 1.317 / 1.313 |

* The dense combined plan replaced 847,872 support seeks with 302,592
  seeks and 3,840 degree probes. It won 31/36 Rust cases and 22/36
  HTTP cases. HTTP `order-64-6` still regressed to 0.904×.
* Grouping alone won **all 12** sparse cases on each interface. Adding
  both proofs reduced seeks to 786,436 from 1,310,694 but added 524,292
  probes. Grouping alone had the better p99 on both interfaces.
* For small cases the combined kernel won just 4/42 in Rust, including
  a loss to 0.623× on `bridge-3-2`. Under pressure, `dag-128-2` fell
  to 0.740× on HTTP. The experiment gives no basis to switch defaults.
* Narrow ranks used 107,268 bytes across dense SCC workspaces versus
  429,072. These are sums of individual reservations. The sparse Rust
  peak actually rose from 61.0 to 66.4 MiB with packing. Process memory
  includes workers, file pages and allocator behavior.

Pooled request latency is in milliseconds. QPS counts sequential timed
calls per summed request second and RSS is peak worker MiB. The
distribution mixes case sizes. It cannot predict a concurrent service.

| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| dense | Rust | closed-count | 1.300 | 8.572 | 9.683 | 360.2 | 45.6 |
| dense | Rust | closed-grouped | 1.264 | 9.404 | 11.030 | 344.2 | 47.5 |
| dense | Rust | closed-compressed | 1.123 | 4.469 | 4.522 | 540.3 | 39.5 |
| dense | HTTP | closed-count | 1.735 | 9.734 | 10.531 | 296.9 | 117.0 |
| dense | HTTP | closed-grouped | 1.795 | 10.576 | 11.854 | 285.5 | 113.0 |
| dense | HTTP | closed-compressed | 1.563 | 5.241 | 5.397 | 428.6 | 53.1 |
| sparse | Rust | closed-count | 44.993 | 53.278 | 54.386 | 24.2 | 61.0 |
| sparse | Rust | closed-grouped | 33.750 | 44.113 | 44.493 | 30.6 | 71.0 |
| sparse | Rust | closed-compressed | 32.508 | 52.573 | 53.113 | 29.4 | 67.2 |
| sparse | HTTP | closed-count | 45.319 | 54.003 | 56.880 | 23.6 | 117.0 |
| sparse | HTTP | closed-grouped | 35.658 | 44.797 | 45.110 | 29.6 | 106.0 |
| sparse | HTTP | closed-compressed | 33.999 | 53.783 | 54.142 | 28.3 | 99.0 |

## Reproduce

```sh
r=bench/results/crj-packing
python3 -B bench/vldb/crj/replay_campaign.py "$r" > summary.json
cmp "$r/summary.json" summary.json
python3 -B bench/vldb/crj/packing_effects.py "$r" > effects.json
cmp "$r/effects.json" effects.json
bash bench/vldb/crj/packing.sh "$base" "$candidate" "$scratch"
```

Replay works offline. The final command requires Linux, a new scratch
directory and [the pinned binary sets](crj-producers.md#reproduction-and-independent-validation).
The manifest records both binary digests per interface. The replay
recomputes multiplicities from generated relations and verifies
that each successful count returns one result without witness emission.
