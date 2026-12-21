# Fan-mask reuse separates pair checks from traversal work

The ten policies returned the expected answers on all **24,560** attempts,
including warmups and diagnostic calls. The 14 targeted fan cases have
two scales, 128 and 4,096 centers, and seven shapes at each scale.
The held-out comparison has 54 other cases. The tiny and training suites
add 18 and 54 diagnostic cases per policy.

```mermaid
flowchart LR
  subgraph Before
    F[Enumerate a fan] --> X[Test every pair]
    X --> J[Proof or traversal]
  end
  subgraph After
    C[Ordered fan] --> H{Exact or contained match}
    H -->|yes| R[Replay stored truth in row order]
    H -->|no| P[Test pairs and store the mask when eligible]
    P --> Q[Proof or traversal]
  end
```

## Results

Each policy saw 1,142,592 fan rows and 68,178 distinct pairs in total.
Plain traversal used 67,876 cursor events, including 25,428 edges.
Exact matching skipped 732,332 candidate checks. Allowing a contained
match skipped 732,432. It reused a larger matrix on 3,168 groups but
saved just 100 additional checks. Both strategies left cursor work
unchanged. The 54 held-out cases registered no mask hits. The
[earlier WDBench test](crj-posting-fan.md) even found fewer skips with
contained matches than with exact lookup alone.

Geometric means below weight each query equally. Each ratio divides the
control median by the treatment median. A value over one favors the
treatment. The comparisons use the same worker binary for each side.

| Cases | Control and treatment | Rust ratio | Rust wins / losses | HTTP ratio | HTTP wins / losses |
|---|---|---:|---:|---:|---:|
| Fans | Plain to contained | 1.154 | 10 / 4 | 1.071 | 8 / 6 |
| Fans | Exact to contained | 0.994 | 7 / 7 | 1.018 | 10 / 4 |
| Held out | Plain to contained | 0.975 | 24 / 30 | 1.007 | 31 / 23 |
| Held out | Exact to contained | 0.962 | 21 / 33 | 0.995 | 27 / 27 |

The greatest plain-to-contained HTTP loss among fan queries was on
`fan-subset-128`, with a ratio of 0.695. Rust lost most on `fan-wide-128`
at 0.835. Wide groups exceed the eight-member mask limit. No traversal
work can explain the large swings on the held-out controls. Two mirrored
blocks provide limited evidence for the smaller timing differences.
There is no basis here for enabling the mask policy by default.

### Latency and throughput

The [complete summaries](../bench/results/crj-fan-gcp/summary.json) give
all ten arms. Percentiles use request clocks in milliseconds. Serial
queries per second use summed wall time for timed calls, excluding worker
startup and warmups. RSS is peak worker memory in MiB. Rust calls the
embedded ID interface. HTTP includes the loopback request and response.
`main` here identifies the frozen predecessor.


| Suite | Interface | Policy | p50 | p95 | p99 | QPS | RSS |
|---|---|---|---:|---:|---:|---:|---:|
| fans | Rust | main | 3.639 | 134.052 | 143.533 | 25.5 | 139.6 |
| fans | Rust | meeting | 0.830 | 33.749 | 38.958 | 97.0 | 147.0 |
| fans | Rust | fan-plain | 0.778 | 27.321 | 29.201 | 164.3 | 72.5 |
| fans | Rust | fan-exact | 0.802 | 27.884 | 29.570 | 181.9 | 95.3 |
| fans | Rust | fan-restrict | 0.765 | 27.411 | 28.478 | 182.1 | 82.1 |
| fans | HTTP | main | 5.322 | 138.040 | 145.762 | 25.0 | 195.2 |
| fans | HTTP | meeting | 2.043 | 36.336 | 43.510 | 91.3 | 212.8 |
| fans | HTTP | fan-plain | 1.710 | 30.465 | 33.050 | 153.9 | 121.9 |
| fans | HTTP | fan-exact | 1.742 | 31.160 | 33.551 | 164.0 | 121.0 |
| fans | HTTP | fan-restrict | 1.697 | 31.009 | 32.629 | 166.5 | 112.1 |
| held | Rust | main | 0.354 | 30.061 | 330.891 | 82.7 | 26.9 |
| held | Rust | meeting | 0.235 | 4.148 | 185.437 | 225.4 | 30.7 |
| held | Rust | fan-plain | 0.230 | 4.157 | 186.846 | 224.7 | 31.2 |
| held | Rust | fan-exact | 0.225 | 4.123 | 186.936 | 224.3 | 28.9 |
| held | Rust | fan-restrict | 0.234 | 4.109 | 186.525 | 224.9 | 28.8 |
| held | HTTP | main | 0.988 | 31.024 | 356.323 | 75.3 | 81.1 |
| held | HTTP | meeting | 0.746 | 5.262 | 187.916 | 201.4 | 90.1 |
| held | HTTP | fan-plain | 0.750 | 5.251 | 188.536 | 201.1 | 86.1 |
| held | HTTP | fan-exact | 0.733 | 5.348 | 186.944 | 203.1 | 86.2 |
| held | HTTP | fan-restrict | 0.735 | 5.265 | 189.558 | 200.3 | 88.9 |

## Reproduction

Run on an idle GCP n2-highmem-4 with four vCPUs, two physical cores,
31 GiB visible memory and pd-ssd storage. This run used Ubuntu 24.04
and Rust 1.100.0. The harness pins a single boot and checks all four
executables before and after the run. Each process uses four Rayon
threads, a 256 MiB query budget, a 128 MiB cache and a 10 s deadline.
One untimed diagnostic pass per policy precedes timing. Each timed
block uses forward and reverse policy order with new processes. Each
launch uses one warmup and three timed passes.

Build `triplelight` with `cargo build --release --locked --features server --bin triplelight`
and `wdbench-ids` with `cargo build --release --locked --features spool --bins`
from `bench/vldb/wdbench` for each pinned revision. Place both executables
in a separate directory per revision.

| Role | Revision |
|---|---|
| Frozen predecessor | [adf1826b](https://github.com/odysa/triplelight/commit/adf1826bb29dd4ffcf7e0fd0198b901e267dfd56) |
| Fan worker | [0aa977a4](https://github.com/odysa/triplelight/commit/0aa977a4c623321f0528ec22d7ed580ec7415b09) |

```sh
bash bench/vldb/crj/fan_masks.sh "$PREDECESSOR" "$CANDIDATE" "$FRESH"
```

Replay the published compressed receipts without cloud access. The first
command regenerates workloads, validates answers and checks worker schedules.
The second compares the two dispatch traces, checks mask counts and
rebuilds the ledger of losses.

```sh
r=bench/results/crj-fan-gcp
python3 -B bench/vldb/crj/replay_campaign.py "$r" | cmp - "$r/summary.json"
python3 -B bench/vldb/crj/fan_effects.py "$r" | cmp - "$r/effects.json"
```
