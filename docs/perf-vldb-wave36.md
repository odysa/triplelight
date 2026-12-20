# Wave 36 · Scan disconnected edges once and check the product before allocation

A server with a 1 MiB query budget used over 120 MiB of resident memory
when rejecting a million-row Cartesian result. With an exact check before
allocation, peak RSS stayed below 26 MiB in all four candidate processes.
At four Rayon threads the median time to return the error fell from
14.74 to 0.55 ms. This measures a successful refusal. The valid queries
below measure complete answers.

## When the size is known

```mermaid
flowchart TD
  subgraph Before
    A[Input bindings] --> B[Probe the edge once per row]
    B --> C[Grow the output and check its size]
  end
  subgraph After
    D[Input bindings] --> E{One shared interval with distinct free slots}
    E -->|No| F[Existing bound or diagonal probe]
    E -->|Yes| G{Budgeted}
    G -->|Yes| H[Count the interval and check input plus output]
    H -->|Too large| I[Return memory error]
    H -->|Fits| J[Scan one result group]
    G -->|No| J
    J --> K[Copy only new slots into each input in order]
  end
```

The test checks every row. A variable bound even once changes the interval.
A repeated free variable can discard off-diagonal tuples and makes the raw
interval count unsuitable. A pushed range takes its existing route first.
When the test passes, all rows bind the same new columns in the same order.
For `n` input rows of width `w` and `m` matches, charge `8 × w × n × (1 + m)`
bytes for the live ID arrays using saturating arithmetic. A missing constant
or empty interval returns no rows. The query budget covers operator working
memory. The process also holds executable code, threads, dictionaries and
caches.

Without a budget, skip the count. Scan once, keep the first group in the
output itself, and reserve the remaining length from that actual group.
Copy each incoming binding, replacing only the new columns. This preserves
input order, scan order and duplicate multiplicities. Cancellation checks
continue during replay. Materializing the output still takes work proportional
to its size.

## Reject and recover over HTTP

The refused pattern has 2,048 × 512 bindings. Every request returned HTTP
503 with the expected memory error. After each refusal a point query on the
same server returned the expected 16-row typed bag. Both warmups and all
nine measured pairs per start passed, 88 refusals and 88 recovery checks
overall. Peak MiB is Linux VmHWM for each server lifetime, including recovery.

| Threads | A ms | A peaks MiB | B ms | B peaks MiB |
|---:|---:|---:|---:|---:|
| 1 | 14.423 | 123.27, 122.66 | 0.588 | 25.48, 25.50 |
| 4 | 14.744 | 121.24, 121.43 | 0.547 | 25.54, 25.64 |

## Complete typed results

Each cell shows A → B in ms. `product` returns three columns. `duplicate`
projects away both keys but retains every copy. `exhausted` skips exactly
49,152 solutions. `reverse` fixes the right object. `connected` and
`repeated` exercise the ordinary and diagonal paths. The repeated-variable
HTTP case was slightly slower in both runs. The 49,152-row product sends
over 5 MB of JSON, so its HTTP time moves less than its ID time.

| Threads | Pattern | Rows | HTTP | Owned Rust | IDs |
|---:|---|---:|---:|---:|---:|
| 1 | connected | 192 | 0.525 → 0.497 | 0.076 → 0.040 | 0.024 → 0.025 |
| 1 | duplicate | 49,152 | 4.011 → 3.515 | 4.911 → 4.157 | 0.766 → 0.427 |
| 1 | exhausted | 0 | 1.236 → 0.742 | 0.671 → 0.265 | 0.638 → 0.284 |
| 1 | product | 49,152 | 6.414 → 6.337 | 12.397 → 11.536 | 0.706 → 0.343 |
| 1 | repeated | 3,072 | 1.355 → 1.410 | 0.949 → 0.879 | 0.604 → 0.602 |
| 1 | reverse | 1,536 | 0.662 → 0.600 | 0.210 → 0.159 | 0.041 → 0.027 |
| 4 | connected | 192 | 0.551 → 0.523 | 0.040 → 0.041 | 0.018 → 0.019 |
| 4 | duplicate | 49,152 | 3.968 → 3.317 | 3.145 → 2.666 | 0.765 → 0.423 |
| 4 | exhausted | 0 | 1.289 → 0.722 | 0.637 → 0.277 | 0.620 → 0.275 |
| 4 | product | 49,152 | 6.622 → 6.427 | 6.734 → 6.009 | 0.696 → 0.348 |
| 4 | repeated | 3,072 | 1.393 → 1.417 | 0.933 → 0.881 | 0.587 → 0.600 |
| 4 | reverse | 1,536 | 0.659 → 0.613 | 0.209 → 0.156 | 0.029 → 0.027 |

## Reproduction

[Measurements](../bench/results/vldb-wave36/) use one x86-64
`n2-highmem-4` boot. A is `1da0fdca`, B is `cad86aaf`. For each pair use
the mean of the two fresh process medians per arm in ABBA order, with two
warmups and nine timed calls per process. Statistics were enabled with a
6,144 MiB cache limit. The [driver](../bench/vldb/products.py) constructs
a 3,168-triple fixture, computes typed bag digests directly from integer
ranges and checks all three interfaces against them. The two thread counts
use the same binaries, requests, input and store manifest. These cases
isolate the operator and do not estimate mixed workload performance.

Build both revisions with `cargo build --locked --release --features server
--bin triplelight --example embedded_bench`, saving the release directories
in `$A` and `$B`. Run from B with two fresh work directories.

```sh
for t in 1 4; do
  RAYON_NUM_THREADS=$t python3 bench/vldb/products.py "work-$t" \
    --baseline "$A" --release "$B" --runs 9
done
```
