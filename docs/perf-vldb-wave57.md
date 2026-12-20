# Wave 57. A two-leaf OPTIONAL over ordered bindings

If both right patterns bind a new variable from the same bound center, their successful matches form a product. If either arm misses, OPTIONAL returns the original row once. Computing one arm and materializing its intermediate rows can do substantial work for a product that is empty.

For an unfiltered conjunction, first check for a constant absent from the snapshot or an entirely ground right side. In a triple set the fully bound BGP can contribute at most one unchanged mapping per left row. For the two-leaf specialization, check every left row for a bound, nondecreasing center and two distinct free leaves. Seek the next candidate in the smaller predicate and copy misses across gaps. At a matched center, read each tail once in the greedy degree order. The first group of outputs supplies the inner tail for later groups. Repeated centers retain the payload and multiplicity of each left mapping. Shared leaves, partially bound leaves and filters have a general path.

```mermaid
flowchart LR
  subgraph Before
    L[Left rows] --> B[Evaluate a right BGP per row]
    B --> J[Matches or one unchanged row]
  end
  subgraph After
    C[Check complete binding shape] --> G[Ground group or missing constant]
    G --> K[Keep each left row once]
    C --> A[Two independent leaves in center order]
    A --> S[Seek both tails and skip miss ranges]
    S --> P[Charge product then emit or keep one row]
    C --> F[General right-side evaluation]
  end
```

## Matched experiment

The [13 generated cases](../bench/vldb/optional_spokes.py) use 65,536 seeds and 269,313 triples. The two builds were `15e96bbe` and `9d1127a2`. This first change isolates the star operator. [Wave 58](perf-vldb-wave58.md) uses the second executable as its baseline for a separate experiment.

Both experiments ran on the same GCP n2-highmem-4 boot `9384d36d-f88a-4864-9529-5b2fd12be749`. Each used four index orders, statistics enabled and a 6,144 MiB cache. With Rust release builds and the server feature, `modes.py` ran two warm-ups and seven timed executions per start in ABBA order. A cell sums per-query means of the two process medians in ms. HTTP includes a full JSON drain. Owned Rust and embedded IDs include walking the entire result and time destruction separately. All three APIs agreed with the independently generated typed bags. These are synthetic controls, with no claim about workload frequency.

| Rayon workers | HTTP | Owned Rust | Embedded IDs |
|---:|---:|---:|---:|
| 1 | 2,214.249 → 634.673 | 2,327.652 → 677.137 | 2,162.262 → 515.778 |
| 4 | 2,187.856 → 599.762 | 2,205.914 → 587.664 | 2,143.482 → 520.175 |

Each column improved on 12/13 cases at each worker setting. At four workers the duplicate case returned 131,072 rows with HTTP time moving from 282.666 to 32.953 ms. The filtered general control moved from 139.018 to 139.209 ms on HTTP and from 141.488 to 142.903 ms on owned Rust. The partial control moved from 270.928 to 276.196 ms on IDs.

For the separate 1 MiB working-memory controls the output would have 262,144 rows. All 48 requests across both binaries, worker counts, orders and six trials per order returned a memory-specific HTTP 503 and passed the follow-up answer check. At four workers the median refusal over both orders moved from 3.196 to 2.390 ms. Maximum observed server high-water marks were 53.73 and 48.94 MiB, including cache and runtime.

## Checks and reproduction

The Rust comparison exercises four orientations across 256 tiny graphs with duplicate centers and distinct payloads. A semantically inert filter forces the reference alternative. Other tests exercise unsorted inputs, shared leaves, partial bindings and failed reservations.

The [raw reports](../bench/results/vldb-wave57/) include the original queries' digests, expected typed results and every refusal and recovery. Check both waves offline with Python 3.10+ from the repository root.

```sh
python3 bench/vldb/check_optional_runs.py bench/results
```

For fresh timings set `A` and `B` to the release directories with both `triplelight` and `examples/embedded_bench`, and `D` to a new directory on Linux. Choose `optional_spokes` for this pair or `optional_replay` for the next pair.

```sh
driver=bench/vldb/optional_spokes.py
python3 "$driver" prepare "$D" --binary "$A/triplelight"
for t in 1 4
do
  export RAYON_NUM_THREADS=$t
  python3 bench/vldb/modes.py "$D/queries" "$D/store" "$D/modes-$t.json" \
    --baseline "$A" --release "$B" --runs 7
  python3 bench/vldb/path_membership.py verify "$D" "$D/modes-$t.json"
  python3 "$driver" pressure "$D/pressure-$t.json" --directory "$D" \
    --baseline "$A/triplelight" --binary "$B/triplelight" --runs 6
done
```
