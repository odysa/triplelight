# Wave 37 · Reuse an anchored path and stop at a requested prefix

Across 19 generated path queries, the sum of HTTP medians fell from
448.02 to 42.25 ms. Decoded Rust fell from 408.02 to 32.94 ms and IDs
from 409.93 to 32.75 ms. One dense forward traversal accounts for about
40% of the HTTP savings. The direct traversal was slightly slower over
HTTP. This experiment targets a particular family of plans. WDBench
and mixed query workloads need separate measurements.

## Preserve one result per matching edge

```mermaid
flowchart TD
  subgraph Before
    A[Materialize left edges] --> B[Look for reachable endpoints]
    B --> C[Join, project and slice]
  end
  subgraph After
    D[One edge and an anchored path] --> E[Walk from the fixed endpoint]
    E -->|Over work limit| F[Use original join]
    E -->|Complete| G{Selective reachable set}
    G -->|Yes| H[Ordered lookups or merge]
    G -->|No| I[Scan and test membership]
    H --> J[Stop at requested prefix when safe]
    I --> J
  end
```

Consider `?item :cat/:up* :root`. A category can have several routes to
the root. Its presence in the reachable set answers the second half of
the join exactly once, regardless of the number of routes. An item with
two qualifying category edges still contributes two bindings. The walk
adds the anchor immediately for `*` and `?`. For `+`, a cycle must reach
the anchor before it can qualify.

The one-edge specialization starts with one empty binding. It bounds
speculation by the smaller of 262,144 nodes and one sixteenth of the
incoming predicate's cardinality. Under a memory budget, at most one
node per 128 available bytes is admitted. The traversal also counts
every visited edge against eight times the node limit. Exceeding either
limit discards the speculative walk and uses general evaluation.

When the complete key set is small, probes use subject or object order.
Object probes also check the total number of matches before accepting
the cost of restoring subject order. The alternative is a sequential
predicate scan with set membership. The returned edge order matters
for predictable local slices even though SPARQL leaves the order of
these requests unspecified.

A separate path handles a simple breadth-first traversal with at most
4,096 requested results, including the offset. For a joined slice, use
sorted subject keys, an ordered merge of object postings or a sequential
scan. Stop after the needed prefix. The generic operator still handles
more complex paths. [Differential tests](../tests/query/paths/mod.rs)
compare complete ordered rows and offsets, including cases where a
projected result alone could conceal a wrong witness.

## Direct comparison

The [fixture](../bench/vldb/path_stress/README.md) has 625,002 triples,
240,000 items, a 4,096-category tree and a separate cycle. An independent
Python traversal computes the expected counts. Every count returns
one row. The other six cases use `OFFSET 5 LIMIT 17` as part of their
original query and return all 17 bindings. All 19 typed bags matched in
all three modes in each of the four comparisons.

A is `a099f315` and B is `3a5a3554`. Each cell shows A → B in ms.
One x86-64 n2-highmem-4 boot, four Rayon threads, statistics enabled
and a 6,144 MiB cache. Each mode starts processes in ABBA order and
uses two warmups and seven timed executions per query per start.
Entries are means of the two process medians per binary. The first
HTTP column includes receiving the full response. Owned Rust decodes
terms. IDs ends at the ID result boundary. Each comparison uses the
same store manifest and query hashes. Later module integration moved
prefix selection into the solution sequence layer.

| Query | Rows | HTTP | Owned Rust | IDs |
|---|---:|---:|---:|---:|
| chain | 17 | 1.009 → 0.508 | 0.358 → 0.026 | 0.349 → 0.022 |
| cycle | 1 | 19.001 → 0.639 | 17.057 → 0.138 | 17.016 → 0.139 |
| dense | 1 | 32.909 → 14.726 | 30.522 → 14.047 | 30.547 → 14.335 |
| direct | 1 | 0.477 → 0.493 | 0.020 → 0.026 | 0.028 → 0.019 |
| fan | 17 | 5.694 → 0.469 | 4.696 → 0.033 | 4.746 → 0.023 |
| forward-dense | 1 | 176.223 → 14.890 | 164.623 → 14.263 | 165.519 → 14.315 |
| forward-small | 1 | 19.236 → 0.708 | 17.909 → 0.194 | 17.992 → 0.144 |
| inverse-fan | 17 | 8.244 → 0.497 | 7.300 → 0.051 | 7.270 → 0.027 |
| joined-merge | 17 | 14.508 → 0.518 | 12.871 → 0.085 | 12.855 → 0.046 |
| joined-scan | 17 | 14.456 → 0.687 | 12.738 → 0.252 | 12.856 → 0.206 |
| joined-subject | 17 | 16.146 → 0.450 | 14.398 → 0.026 | 14.363 → 0.012 |
| leaf | 1 | 19.451 → 0.446 | 17.058 → 0.037 | 17.313 → 0.020 |
| middle | 1 | 21.776 → 3.374 | 18.629 → 2.697 | 18.609 → 2.632 |
| missing | 1 | 18.800 → 0.495 | 17.552 → 0.031 | 17.421 → 0.018 |
| optional | 1 | 22.124 → 0.524 | 20.661 → 0.080 | 20.640 → 0.041 |
| positive | 1 | 18.926 → 0.679 | 17.128 → 0.186 | 17.545 → 0.133 |
| small | 1 | 18.947 → 0.650 | 17.265 → 0.189 | 17.505 → 0.139 |
| subject | 1 | 19.041 → 0.547 | 16.822 → 0.108 | 16.940 → 0.063 |
| tiny | 1 | 1.049 → 0.949 | 0.409 → 0.465 | 0.419 → 0.416 |
| Sum | | 448.018 → 42.247 | 408.017 → 32.935 | 409.933 → 32.749 |

## Separating the changes

Each table is an independent ABBA comparison. The first adds the
bounded anchored walk (`a099f315` → `bbdc66b6`), the second adds early
termination for simple paths (`bbdc66b6` → `602614c3`) and the third
extends prefix execution to joined edges (`602614c3` → `3a5a3554`).
The final change reduces the joined scan's ID time from 0.625 to
0.209 ms, while the sum of all 19 ID medians goes from 31.67 to
32.83 ms. Repeated runs of the same binary also vary. The direct
comparison above avoids multiplying incremental ratios.

### anchored

| Query | Rows | HTTP | Owned Rust | IDs |
|---|---:|---:|---:|---:|
| chain | 17 | 0.972 → 0.898 | 0.385 → 0.352 | 0.347 → 0.343 |
| cycle | 1 | 18.650 → 0.605 | 17.118 → 0.105 | 17.094 → 0.105 |
| dense | 1 | 32.694 → 14.167 | 30.654 → 13.583 | 30.619 → 13.902 |
| direct | 1 | 0.490 → 0.472 | 0.020 → 0.019 | 0.026 → 0.019 |
| fan | 17 | 5.611 → 5.710 | 4.745 → 4.625 | 4.757 → 4.761 |
| forward-dense | 1 | 176.543 → 14.769 | 165.974 → 13.474 | 164.543 → 13.911 |
| forward-small | 1 | 19.077 → 0.680 | 18.186 → 0.163 | 18.252 → 0.138 |
| inverse-fan | 17 | 8.254 → 8.170 | 7.487 → 7.453 | 7.470 → 7.369 |
| joined-merge | 17 | 14.400 → 0.533 | 12.988 → 0.069 | 13.019 → 0.063 |
| joined-scan | 17 | 14.283 → 1.137 | 12.958 → 0.611 | 12.844 → 0.609 |
| joined-subject | 17 | 15.761 → 0.458 | 14.602 → 0.027 | 14.675 → 0.022 |
| leaf | 1 | 19.630 → 0.418 | 17.216 → 0.030 | 17.627 → 0.028 |
| middle | 1 | 21.813 → 3.545 | 18.819 → 2.450 | 19.147 → 2.464 |
| missing | 1 | 18.730 → 0.459 | 17.499 → 0.028 | 17.612 → 0.024 |
| optional | 1 | 21.845 → 0.492 | 20.901 → 0.059 | 20.845 → 0.058 |
| positive | 1 | 18.888 → 0.614 | 17.672 → 0.151 | 17.763 → 0.149 |
| small | 1 | 18.909 → 0.589 | 17.681 → 0.158 | 17.715 → 0.152 |
| subject | 1 | 18.509 → 0.536 | 17.190 → 0.085 | 17.491 → 0.082 |
| tiny | 1 | 1.007 → 0.904 | 0.438 → 0.435 | 0.442 → 0.438 |
| Sum | | 446.066 → 55.154 | 412.532 → 43.876 | 412.290 → 44.637 |

### prefixes

| Query | Rows | HTTP | Owned Rust | IDs |
|---|---:|---:|---:|---:|
| chain | 17 | 1.056 → 0.490 | 0.376 → 0.019 | 0.336 → 0.021 |
| cycle | 1 | 0.588 → 0.630 | 0.131 → 0.117 | 0.109 → 0.116 |
| dense | 1 | 14.402 → 14.413 | 13.636 → 13.588 | 13.593 → 13.395 |
| direct | 1 | 0.475 → 0.460 | 0.026 → 0.036 | 0.018 → 0.021 |
| fan | 17 | 5.845 → 0.478 | 4.670 → 0.045 | 4.643 → 0.025 |
| forward-dense | 1 | 14.575 → 14.653 | 13.598 → 13.437 | 13.675 → 13.426 |
| forward-small | 1 | 0.710 → 0.737 | 0.158 → 0.205 | 0.135 → 0.152 |
| inverse-fan | 17 | 8.274 → 0.483 | 7.337 → 0.051 | 7.350 → 0.028 |
| joined-merge | 17 | 0.560 → 0.548 | 0.050 → 0.079 | 0.048 → 0.045 |
| joined-scan | 17 | 1.162 → 1.185 | 0.594 → 0.665 | 0.570 → 0.591 |
| joined-subject | 17 | 0.452 → 0.441 | 0.019 → 0.031 | 0.016 → 0.017 |
| leaf | 1 | 0.450 → 0.489 | 0.022 → 0.035 | 0.022 → 0.023 |
| middle | 1 | 3.609 → 3.578 | 2.421 → 2.721 | 2.393 → 2.679 |
| missing | 1 | 0.451 → 0.465 | 0.019 → 0.033 | 0.018 → 0.026 |
| optional | 1 | 0.495 → 0.541 | 0.040 → 0.082 | 0.040 → 0.059 |
| positive | 1 | 0.636 → 0.671 | 0.128 → 0.184 | 0.128 → 0.139 |
| small | 1 | 0.651 → 0.666 | 0.129 → 0.194 | 0.129 → 0.146 |
| subject | 1 | 0.530 → 0.573 | 0.062 → 0.110 | 0.060 → 0.067 |
| tiny | 1 | 0.932 → 1.018 | 0.415 → 0.466 | 0.405 → 0.436 |
| Sum | | 55.851 → 42.518 | 43.832 → 32.098 | 43.687 → 31.411 |

### joined

| Query | Rows | HTTP | Owned Rust | IDs |
|---|---:|---:|---:|---:|
| chain | 17 | 0.504 → 0.533 | 0.019 → 0.032 | 0.022 → 0.015 |
| cycle | 1 | 0.670 → 0.634 | 0.122 → 0.162 | 0.122 → 0.119 |
| dense | 1 | 14.333 → 15.010 | 13.593 → 14.350 | 13.454 → 14.318 |
| direct | 1 | 0.485 → 0.455 | 0.026 → 0.028 | 0.019 → 0.019 |
| fan | 17 | 0.463 → 0.462 | 0.033 → 0.033 | 0.024 → 0.023 |
| forward-dense | 1 | 14.492 → 14.891 | 13.594 → 14.342 | 13.498 → 14.343 |
| forward-small | 1 | 0.626 → 0.682 | 0.176 → 0.168 | 0.167 → 0.149 |
| inverse-fan | 17 | 0.482 → 0.449 | 0.041 → 0.040 | 0.037 → 0.026 |
| joined-merge | 17 | 0.510 → 0.477 | 0.063 → 0.065 | 0.058 → 0.047 |
| joined-scan | 17 | 1.182 → 0.667 | 0.630 → 0.236 | 0.625 → 0.209 |
| joined-subject | 17 | 0.437 → 0.403 | 0.026 → 0.020 | 0.021 → 0.012 |
| leaf | 1 | 0.458 → 0.427 | 0.029 → 0.028 | 0.027 → 0.020 |
| middle | 1 | 3.465 → 3.405 | 2.766 → 2.711 | 2.655 → 2.719 |
| missing | 1 | 0.416 → 0.458 | 0.027 → 0.025 | 0.025 → 0.018 |
| optional | 1 | 0.531 → 0.491 | 0.063 → 0.060 | 0.061 → 0.041 |
| positive | 1 | 0.664 → 0.619 | 0.163 → 0.159 | 0.160 → 0.137 |
| small | 1 | 0.634 → 0.598 | 0.169 → 0.162 | 0.166 → 0.139 |
| subject | 1 | 0.569 → 0.569 | 0.090 → 0.085 | 0.087 → 0.065 |
| tiny | 1 | 0.993 → 0.992 | 0.450 → 0.432 | 0.443 → 0.414 |
| Sum | | 41.914 → 42.224 | 32.078 → 33.137 | 31.670 → 32.834 |

## Repeat and audit

Build each version with `cargo build --release --locked --features server
--bin triplelight --example embedded_bench`. Save release directories in
`$A` and `$B`. Run the generator from the final version, choosing a fresh
output directory for each pair.

```sh
RAYON_NUM_THREADS=4 python3 bench/vldb/path_stress/run.py work \
  --baseline "$A" --release "$B" --runs 7 --joined-slices --modes http owned ids
r=bench/results/vldb-wave37
cmp work/oracle.json "$r/oracle.json"
python3 bench/vldb/mode_summary.py work/queries "$r/total.json"
python3 bench/vldb/mode_summary.py work/queries \
  "$r/anchored.json" "$r/prefixes.json" "$r/joined.json"
```

The [reports](../bench/results/vldb-wave37/) include process samples,
binary identities and query checksums. The oracle includes the source
checksum and complete typed answers as row counts and digests.
