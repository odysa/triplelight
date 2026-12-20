# Wave 31 · Keep a query worker available during large HTTP replies

Four stalled readers delayed a point query for 4.78 and 4.81 seconds
on the default server. With `--isolate-streams` the two observations
were 0.7 and 0.8 ms. In a mixed workload the flag also increased median
large-response latency by 61% and raised peak server memory. Enable it
when short requests are particularly sensitive to slow readers.

## How work is assigned

```mermaid
flowchart LR
  subgraph Before
    A[Query worker] --> B[Compute result]
    B --> C[Write all windows on the same worker]
  end
  subgraph After
    D[Query worker] --> E[Compute result and first window]
    E --> F{Eligible and other workers writing}
    F -->|No| G[Write inline]
    F -->|Yes| H{Ready receiver}
    H -->|No| G
    H -->|Yes| I[Transfer response and snapshot to idle writer]
    I --> J[Query worker accepts another request]
  end
```

The default remains inline. Both server commands can start up to
four extra writers, capped at the query worker count. Only a ready
receiver can accept a result. Zero-capacity channels keep the number
of live results bounded. The handoff requires a multi-window JSON
SELECT with no computed scratch terms and at most 32 MiB of allocated
ID and initial formatting buffers. HTTP/1.0, explicit transfer
preferences and queries with a memory budget stay inline. The check
on concurrent writes is a scheduling hint. The hard limit comes
from the number of writer threads.

Writers hold the snapshot while sending the response. A slow reader
can therefore extend the lifetime of an old generation. If enough
clients stall, both pools can fill. A socket write timeout measures
idle time, so progress can extend a response beyond that interval.

## Controlled experiment

The [workload and validator](../bench/vldb/fairness.md) ran the
same release binary from `353182e4` with the flag absent (A) or
present (B). Each case used four new server processes in ABBA order
on one GCP n2-highmem-4 boot with four vCPUs on two cores, 31 GiB
RAM, Ubuntu 24.04, a 50 GB SSD, Rust 1.100.0, four Rayon threads,
four HTTP workers, a 6,144 MiB cache and statistics off.

The synthetic LUBM stress graph supplies a one-row point lookup, a
50-row join and Q14 with 1,200,000 rows and 102,568,938 JSON bytes.
A reference process checked all three typed results against independent
expectations. The client checked every complete body byte for byte
after timing. Across the concurrent runs, 113,996 timed requests
returned 367,987,553,544 body bytes. This excludes warm-ups and the
separate slow-reader cases. HTTP time includes connection setup and
transfer through the final byte. Client validation between requests
affects the closed-loop rates.

### Eight clients

Reported values are means of the two per-start statistics. The
[concurrent runs](../bench/results/vldb-wave31/steady.json.gz) used
112 rounds distributed over clients after one warm-up cycle per client.
Mixed rounds include one Q14 and eight point and join pairs. In a burst,
seven clients share the Q14 work and one repeatedly issues short queries.
The [short-only control](../bench/results/vldb-wave31/points.json.gz)
used 2,000 point and join pairs. Both reports include the smaller client
counts, absolute timings and executable hashes.

| Workload | Query | Requests/s | p50 ms | p95 ms |
|---|---|---:|---:|---:|
| Mixed | Point | 145.82 → 145.97 | 1.48 → 1.52 | 131.17 → 13.44 |
| Mixed | Join | 145.82 → 145.97 | 1.63 → 1.81 | 22.74 → 8.39 |
| Mixed | Q14 | 18.23 → 18.25 | 207.79 → 334.42 | 246.02 → 398.48 |
| Burst | Point | 17.53 → 285.52 | 0.61 → 0.31 | 162.29 → 4.71 |
| Burst | Join | 17.53 → 285.52 | 1.04 → 0.53 | 163.83 → 5.10 |
| Burst | Q14 | 18.98 → 18.41 | 332.35 → 332.10 | 397.42 → 389.96 |
| Large only | Q14 | 18.84 → 18.80 | 381.94 → 375.45 | 428.95 → 451.98 |
| Short only | Point | 8,421.90 → 8,073.25 | 0.36 → 0.37 | 0.67 → 0.71 |
| Short only | Join | 8,421.90 → 8,073.25 | 0.47 → 0.49 | 0.83 → 0.87 |

Mixed point p99 fell from 172.53 to 42.01 ms. Mixed Q14 p99 rose
from 322.37 to 427.35 ms, and mean peak server RSS rose from 434 to
474 MiB. Burst point counts were 112 and 95 for A, 1,704 and 1,770
for B. The second A start had too few observations for a p99. We use
p95 for both. Short-only throughput fell 4.1% in the longer control.
These small numbers of independent starts cannot establish tail
guarantees. A closed-loop test also changes the arrival rate when
requests speed up.

### Stalled readers

Four clients read one body byte and then stopped. The server used
a 2,500 ms write idle timeout. The point lookup with those sockets
open took 4,783.1 and 4,813.5 ms for A and 0.7 and 0.8 ms for B.
After releasing the sockets, all four point lookups finished in under
1 ms. The driver also aborted 12 responses per start after checking
prefixes and then verified a complete Q14. These are two observations
per configuration, so no percentile is reported.

## Reproduce

```sh
export RAYON_NUM_THREADS=4
python3 bench/vldb/test_fairness.py
python3 bench/vldb/fairness.py "$bin" "$bin" "$base" steady.json.gz \
  --clients 1 4 8 --cases small large mixed burst slow --rounds 112 \
  --stalled 4 --idle-ms 2500 --isolate
python3 bench/vldb/fairness.py "$bin" "$bin" "$base" points.json.gz \
  --clients 1 4 8 --cases small --rounds 2000 --isolate
```
