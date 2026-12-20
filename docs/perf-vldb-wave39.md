# Wave 39 · Probe one OPTIONAL predicate for a batch of left bindings

Across ten generated queries at four Rayon threads, the sum of HTTP
medians fell from 401.38 to 137.41 ms. Owned Rust fell from 406.42 to
106.63 ms and IDs from 363.80 to 66.54 ms. The largest drop came from
a chain of OPTIONALs. The expression-guarded case and the plain lookup
were slightly slower over HTTP.

## One expansion per left row, one probe per adjacent key

```mermaid
flowchart TD
  subgraph Before
    A[Left rows] --> B[Evaluate right group for each mapping]
    B --> C[Merge matches and retain misses]
  end
  subgraph After
    D[Left rows] --> E{Single eligible predicate}
    E -->|Yes| F[Count free pairs if budgeted]
    F --> G[Probe or reuse an adjacent range]
    E -->|No| H[Evaluate general left join]
    G --> I[Grow output under a shared reservation]
    H --> I
  end
```

The fast path requires a known predicate, two distinct variable slots,
no expression on the left join and no nested triple terms. It tests
the bound endpoints for each input mapping. A hit can expand that
mapping several times. A miss keeps it exactly once. Adjacent equal
keys reuse the prior output range in index order. When both endpoints
are free, all such rows can replay the same predicate range. EXPLAIN
shows one operator with the batch's input and output counts. Tests
check both the batch and repeated calls in the general plan.

With a memory budget, every left mapping implies at least one output.
Account for that minimum, live input payloads and vector headers before
expansion. For a free pair, the exact predicate count in the active
graph also gives a lower bound on additional rows. Reject an impossible
expansion before reading its first row. For other cases, charge extra
space as new matches arrive. A successful query still returns all rows.
Tests cover failures and cancellation, bag multiplicity, graph changes,
correlated conditions, capacity boundaries and unknown predicates.

## Matched full queries

The [fixture](../bench/vldb/optional.md) has 20,000 items and 29,982
triples. Python constructs expected bindings including duplicates,
unbound cells and missing matches. All ten complete typed bags matched
in both binaries and all three modes at both thread counts.

A is `97cb18c4`. B is `e93f005d`. The changes to reservation of spare
capacity and the EXPLAIN tests came later. Each sample below is the
mean of two process medians in ms, A → B. ABBA starts each process
fresh, with two warmups and seven timed requests for each query.
One x86-64 n2-highmem-4 boot, 6,144 MiB cache, statistics on, no
query budget. HTTP drains the response. Owned Rust materializes terms.
IDs returns the ID result.

### Four Rayon threads

| Query | Rows | HTTP | Owned Rust | IDs |
|---|---:|---:|---:|---:|
| adjacent | 59600 | 39.303 → 15.525 | 38.489 → 11.405 | 35.996 → 5.497 |
| bound | 20000 | 27.162 → 4.847 | 26.323 → 3.380 | 24.332 → 1.867 |
| control | 20000 | 3.022 → 3.196 | 1.754 → 1.698 | 0.282 → 0.282 |
| fused | 68130 | 117.688 → 20.103 | 125.825 → 16.129 | 117.157 → 8.850 |
| guarded | 20000 | 29.989 → 30.989 | 31.656 → 30.065 | 30.359 → 28.181 |
| mixed | 40202 | 15.612 → 14.412 | 10.233 → 9.635 | 5.480 → 5.011 |
| nested | 52000 | 70.340 → 19.933 | 71.628 → 14.204 | 62.970 → 6.359 |
| sparse | 20000 | 29.515 → 6.595 | 31.002 → 4.623 | 27.639 → 2.442 |
| standalone | 32000 | 13.734 → 13.045 | 10.119 → 8.733 | 4.797 → 4.265 |
| two | 22857 | 55.009 → 8.760 | 59.385 → 6.754 | 54.784 → 3.786 |
| Sum | | 401.376 → 137.405 | 406.415 → 106.626 | 363.795 → 66.540 |

### One Rayon thread

| Query | Rows | HTTP | Owned Rust | IDs |
|---|---:|---:|---:|---:|
| adjacent | 59600 | 40.701 → 17.106 | 46.288 → 16.883 | 32.893 → 5.567 |
| bound | 20000 | 27.397 → 4.952 | 27.400 → 4.240 | 24.425 → 1.868 |
| control | 20000 | 3.239 → 3.658 | 2.501 → 2.451 | 0.286 → 0.278 |
| fused | 68130 | 120.236 → 22.634 | 132.683 → 24.423 | 116.400 → 8.897 |
| guarded | 20000 | 31.190 → 31.214 | 32.909 → 32.605 | 28.079 → 27.388 |
| mixed | 40202 | 18.946 → 18.150 | 14.086 → 14.003 | 5.524 → 5.036 |
| nested | 52000 | 71.336 → 20.901 | 78.796 → 21.963 | 62.680 → 6.459 |
| sparse | 20000 | 30.146 → 7.345 | 32.602 → 5.939 | 27.840 → 2.343 |
| standalone | 32000 | 17.465 → 16.490 | 15.537 → 14.708 | 4.854 → 4.167 |
| two | 22857 | 55.576 → 9.378 | 71.766 → 8.638 | 63.018 → 3.633 |
| Sum | | 416.233 → 151.830 | 454.566 → 145.853 | 365.999 → 65.636 |

## HTTP budget and offset controls

The separate driver uses one server per binary, in A then B order,
one Rayon thread and five measured requests after two warmups. Each
full response has a second query with OFFSET equal to the expected
cardinality. The latter sends no result rows and may change the plan.
It cannot isolate serialization cost by subtraction. Both the typed
bags and the observed sequence of the full rows matched across binaries.

| Query memory | Full HTTP sum in ms | Offset HTTP sum in ms |
|---|---:|---:|
| Unrestricted | 435.775 → 151.676 | 354.800 → 67.028 |
| 64 MiB | 414.420 → 151.024 | 337.520 → 68.053 |

## Refusal and recovery

A separate pressure sweep compares `97cb18c4` with `69df3622`, including
the refined capacity accounting. Three fresh one-thread servers per
binary per size, alternating the starting binary. Each uses a 1 MiB
query budget. Every expansion must fail with a memory error (HTTP 503)
and the same server must then return a checked point answer. The table
reports the median time to receive the error and the largest child
high water mark across the three processes. RSS includes server state.

| Would-be rows | Refusal ms | Peak MiB |
|---:|---:|---:|
| 80,000 | 33.30 → 25.94 | 38.73 → 25.22 |
| 320,000 | 45.97 → 25.86 | 58.39 → 25.09 |
| 1,280,000 | 98.31 → 31.14 | 122.42 → 22.95 |

## Reproduce

Follow the [generator and driver commands](../bench/vldb/optional.md)
with the two pairs of release directories above. The [reports](../bench/results/vldb-wave39/)
include all trials and the fixture oracle. To check the published mode
reports after generating `work`, use the following commands.

```sh
r=bench/results/vldb-wave39
for t in 1 4
do
  python3 bench/vldb/optional.py verify-modes work "$r/modes-$t.json"
  python3 bench/vldb/mode_summary.py work/queries "$r/modes-$t.json"
done
```
