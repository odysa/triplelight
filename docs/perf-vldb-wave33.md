# Wave 33 · Check common IRI components in one pass

Checking absolute IRIs is work shared by import and verification. On
three synthetic inputs the sum of four-order build medians fell from
23.88 to 17.71 seconds. The verification sum fell from 4.26 to
3.94 seconds. Saved work depends on how often the input contains
simple ASCII names.

## Sufficient condition for skipping component parsing

```mermaid
flowchart TD
  subgraph Before
    A[Absolute IRI] --> B[Check scheme]
    B --> C[Split and validate every component]
  end
  subgraph After
    D[Absolute IRI] --> E[Check scheme]
    E --> F[Classify ASCII bytes and count fragment markers]
    F -->|Context-sensitive or non-ASCII| G[Full component grammar]
    F -->|Multiple fragment markers| G
    F -->|Common alphabet| H{Percent sign present}
    H -->|No| I[Accept exact input]
    H -->|Yes| J[Check each escape]
    J -->|Valid| I
    J -->|Other| G
  end
```

Unreserved ASCII and sub-delimiters are valid in a registered host,
path, query and fragment. A slash or question mark either delimits
a component or is legal there. Only one fragment delimiter can appear.
Each percent sign requires two hexadecimal digits. The proof starts
after the original scheme check. Characters that require knowing the
component, such as colons, brackets and at signs, go through the
original grammar. Unicode also uses that grammar. No input is normalized.

The differential test compares the fast path to the full implementation
on all 16,384 pairs of ASCII bytes in each of five contexts. Additional
cases cover Unicode, authorities, invalid percent escapes and repeated
fragment markers.

## Same-boot measurements

The [main experiment](../bench/results/vldb-wave33/main.json)
compares `7f30ba80` to `14475d2c`. The only code difference is IRI
validation. This baseline predates the later literal change reported in
[Wave 24](perf-vldb-wave24.md). These differences cannot be added to
that change's measured reduction.

Both release builds used Rust 1.100.0 on a GCP `n2-highmem-4` boot
with four vCPUs on two cores, 31 GiB RAM, 50 GB SSD and Ubuntu 24.04.
Each row uses ABBA order for builds and a separate ABBA sequence for
verification on the last baseline snapshot. Times are medians of two
processes per revision. The larger observed peak is reported for RSS
and directory allocation, including output. Allocation was sampled
every 50 ms. All 48 builds matched by SHA-256 at the same input and
order count. All 48 verification trials succeeded.

| Input | Orders and budget | Build s | CPU s | RSS MiB | Allocated MiB | Verify s |
|---|---|---:|---:|---:|---:|---:|
| bsbm | 4 | 8.20 → 5.79 | 24.97 → 16.32 | 478.8 → 484.7 | 330.4 → 330.4 | 1.61 → 1.45 |
| lubm | 4 | 11.46 → 8.79 | 32.14 → 21.85 | 506.8 → 518.6 | 506.5 → 506.5 | 1.86 → 1.75 |
| watdiv | 4 | 4.22 → 3.13 | 12.48 → 8.46 | 290.8 → 289.7 | 211.2 → 211.2 | 0.78 → 0.75 |
| bsbm | 4, 128 MiB | 9.24 → 6.75 | 22.65 → 16.46 | 199.3 → 214.2 | 627.9 → 628.4 | 1.57 → 1.46 |
| lubm | 4, 128 MiB | 12.86 → 10.01 | 29.24 → 21.96 | 202.6 → 233.9 | 676.2 → 678.2 | 1.87 → 1.76 |
| watdiv | 4, 128 MiB | 4.67 → 3.52 | 11.07 → 8.23 | 193.9 → 205.5 | 283.9 → 285.6 | 0.80 → 0.74 |
| bsbm | 6 | 9.19 → 6.82 | 26.64 → 18.04 | 485.6 → 479.6 | 330.4 → 330.4 | 2.19 → 2.00 |
| lubm | 6 | 12.47 → 9.76 | 33.73 → 23.60 | 504.0 → 516.8 | 506.5 → 506.5 | 2.38 → 2.23 |
| watdiv | 6 | 4.66 → 3.55 | 13.24 → 9.21 | 284.8 → 285.7 | 211.2 → 211.2 | 1.02 → 0.97 |

For four orders at 128 MiB, the summed build time fell from 26.77 to
20.28 seconds. Each of those builds had higher peak RSS. The largest
increase was 31.3 MiB on the LUBM-like input. The budget is advisory.
For six orders the summed time fell from 26.31 to 20.13 seconds.

The [pressure controls](../bench/results/vldb-wave33/pressure.json)
include two deliberate hint-collision workloads. The number of local
ID assignments stayed the same. This separates validation cost from
changes in the number of records to merge.

| Input | Build s | CPU s | RSS MiB | Allocated MiB | Local IDs |
|---|---:|---:|---:|---:|---:|
| high-cardinality | 8.15 → 7.74 | 11.77 → 11.24 | 165.6 → 163.7 | 671.4 → 671.4 | 8,600,070 → 8,600,070 |
| seeded | 1.56 → 1.42 | 2.35 → 2.11 | 210.5 → 212.4 | 114.6 → 114.6 | 2,400,020 → 2,400,020 |
| auto | 0.42 → 0.30 | 1.51 → 1.07 | 146.5 → 124.5 | 13.8 → 13.8 | 48 → 48 |

## Reproduce

Build release executables with the server feature. Save them separately
as `A` and `B` and use a new directory for each input generator.

```sh
export RAYON_NUM_THREADS=4
unset TRIPLELIGHT_DEDUP_TERMS TRIPLELIGHT_DEDUP_MAP_MB
cargo test --locked -p triplelight-iri simple_components_agree_with_the_full_grammar
python3 bench/vldb/workload.py input
python3 bench/vldb/build_pressure.py pressure
python3 bench/vldb/storage.py "$A" "$B" input main.json \
    --low-memory 128 --six-orders --sample-space-ms 50
python3 bench/vldb/storage.py "$A" "$B" pressure pressure.json \
    --pressure --sample-space-ms 50
```
