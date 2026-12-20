# Wave 42 · Account for path expansion as the traversal grows

A 1 MiB query budget is small enough to expose transient state. A closure
with 512 parents sharing the same 512 children needs 1,025 distinct
endpoints. Saving an entire layer can hold over a quarter million IDs
before deduplication. Reusing the discovery order as a queue keeps just
one adjacency live. A sequence still emits a row per witness, even when
the 512 rows all project the same endpoint.

```mermaid
flowchart LR
  subgraph Before
    A[Collect layer or graph domain] --> B[Retain pairs and replay bindings] --> C[Check result]
  end
  subgraph After
    D[Scan graph nodes in order] --> E[Reserve capacity in bounded steps]
    E --> F[Expand one adjacency]
    F --> G[Append distinct discoveries to queue]
    G --> F
    G --> H[Charge pairs and binding storage]
  end
```

The bounded path skips the whole-graph adjacency cache and keeps one
sequence memo key at a time. Capacity normally doubles. The last growth
can use the remaining whole slots. The budget estimates query work,
including an allowance for hash entries. Index pages, process overhead,
allocator behavior and the worker pool make RSS a separate measurement.

## Refusal and recovery

The generated graph also has 200,000 incoming edges to one node and
1,024 copies of a traversal. Each row below uses four fresh HTTP servers
in ABBA order, two warmups and seven recorded calls per start. Times are
means of the two start medians in ms. Peak is mean process VmHWM in MiB
including startup. A and B returned HTTP 503 with the expected budget
message in every case. All 216 immediate point reads succeeded, including
warmups. These times measure errors, never completed query throughput.

| Threads | Excess work | Time A → B | Peak A → B |
|---:|---|---:|---:|
| 1 | Identity over graph domain | 31.910 → 0.866 | 75.18 → 64.47 |
| 1 | Incoming closure | 38.995 → 1.385 | 80.79 → 75.92 |
| 1 | Repeated traversal | 30.706 → 4.936 | 172.91 → 71.16 |
| 4 | Identity over graph domain | 25.452 → 0.970 | 76.39 → 65.82 |
| 4 | Incoming closure | 39.067 → 1.785 | 79.05 → 78.95 |
| 4 | Repeated traversal | 30.848 → 4.888 | 154.47 → 68.71 |

## Successful controls

Dense forward, inverse, cyclic and repeated-witness answers matched
the generator's typed bags under 1 MiB. At four threads their HTTP
medians averaged across starts changed from 5.333 to 4.958, 4.913 to
4.881, 5.468 to 5.196 and 0.619 to 0.632 ms respectively. One-thread
inverse took 4.783 to 4.880 ms.

Uncapped sums of per-query means of start medians, in ms, follow. The
broader 19-query set includes sliced joins. Four-thread HTTP changed
little in both sets and IDs got slightly slower. No general speedup is
inferred.

| Workload | Threads | HTTP through final byte | Decoded Rust | ID Rust |
|---|---:|---:|---:|---:|
| Four controls | 1 | 15.291 → 14.625 | 11.718 → 10.967 | 10.183 → 9.857 |
| Four controls | 4 | 14.744 → 14.773 | 10.825 → 10.515 | 9.761 → 9.976 |
| Wave 37 controls | 4 | 40.810 → 40.881 | 31.313 → 30.658 | 30.715 → 31.065 |

## Reproduce

One n2-highmem-4 boot, Rust 1.100.0, release CLI with server and
`embedded_bench`, statistics on and 6,144 MiB cache. A is `21dff220`
and B is `0c98ffee`. Each release directory contains `triplelight` and
`examples/embedded_bench`. The [receipts](../bench/results/vldb-wave42)
include per-start measurements, store and executable hashes. The
`pressure-N` and `modes-N` suffixes give the Rayon thread count.
The unsuffixed pair covers the 19 controls.

```sh
for n in 1 4
do
  RAYON_NUM_THREADS=$n python3 -B bench/vldb/path_pressure.py "memory-$n" \
    --width 512 --leaves 200000 --runs 7 --baseline "$A" --release "$B"
done
RAYON_NUM_THREADS=4 python3 -B bench/vldb/path_stress/run.py controls \
  --baseline "$A" --release "$B" --joined-slices --runs 7 --modes http owned ids
```
