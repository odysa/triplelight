# Wave 44 · Test a fixed path endpoint while producing bindings

A join can bind a variable many times before a later path test rejects
it. In the generated product here, only 12 of 768 candidate bindings
reach the fixed endpoint. With 96 independent prefix rows, pushing the
test into the producer changes the product from 73,728 rows to 1,152.
The join still emits every successful witness, including repeated
solutions whose distinguishing columns will be hidden by projection.

```mermaid
flowchart TD
  subgraph Before
    P[Prefix rows] --> X[Expand the producer into a flat table]
    X --> R[Construct rows] --> M[Test each source for reachability]
  end
  subgraph After
    A[Bind source in the producer] --> B{Safe to select early}
    B -->|Yes| C[Test membership in scan order]
    C --> D[Reuse the surviving independent group across prefix rows]
    B -->|No| E[Keep plan order and select on flat output]
    D --> F[Construct surviving rows]
    E --> F
  end
```

The executor keeps the sparse one-edge path probe first. A fixed join
order permits early selection. A greedy join waits until at most one
pattern can follow, because a changed first row can change the next
decision. Nonparticipating scans keep their order and run the remaining
test on flat IDs. These decisions reuse [the membership search](perf-vldb-wave43.md).

## Time and coverage

Both ABBA comparisons use the same n2-highmem-4 boot, Rust 1.100.0,
a 3,193-triple generated graph, statistics on and a 6,144 MiB index
cache. A is `e8c16974` and B is `1a5d8550`. For each request and mode
we average the medians of two fresh starts per arm. Each start has two
warmups and eleven measured calls. The table sums those averages across
the 16 queries in milliseconds. The count gives how many query averages
were lower for B. These are regression experiments with within-process
repetitions and only two starts per arm.

| Rayon workers | HTTP to final byte | Lower | Rust owned terms | Lower | Rust IDs | Lower |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 22.553 → 10.068 | 11 | 12.229 → 1.990 | 14 | 11.719 → 1.145 | 16 |
| 4 | 22.561 → 10.065 | 8 | 12.563 → 2.267 | 6 | 11.656 → 1.159 | 16 |

Five requests account for the large differences. They are `constant`,
`product`, `product_hidden`, `product_inverse` and `product_miss`.
At four workers these five together took 16.372 → 3.589 ms over HTTP,
11.447 → 1.057 ms with owned terms and 10.723 → 0.490 ms as IDs.
For the other eleven, HTTP rose from 6.189 to 6.476 ms and owned terms
from 1.116 to 1.210 ms. For example, the single-edge broad scan went
from 0.675 to 0.763 ms over HTTP. The aggregate gain depends heavily
on the relative frequency of products. This synthetic suite cannot
establish that frequency in any application.

In a separate traced HTTP run with a 1 MiB query budget, the same five
products went from HTTP 503 to correct answers at **both** thread counts.
Coverage rose from 11/16 to 16/16. Each server then rejected a deliberately
unselective product and correctly answered the recovery request.
The budget covers query working memory and the index cache is separate.
The independent oracle checked complete typed bags, including projected
duplicates, inverse paths and empty output. No response time for an
unsuccessful request contributes to the latency comparison.

## Reproduce

Use the [fixture and driver commands](../bench/vldb/path_producers.md)
with `--runs 11`, first with `RAYON_NUM_THREADS=1` and then with `4`.
Build both revisions with `cargo build --locked --release --features server
--bin triplelight --example embedded_bench`. The oracle, per-start timings,
hashes, plan labels and budget outcomes are in the
[Wave 44 receipts](../bench/results/vldb-wave44). Regenerate the fixture
in `$D` to check the archived four-worker results locally.

```sh
r=bench/results/vldb-wave44
python3 -B bench/vldb/path_membership.py verify "$D" "$r/pair-4.json"
python3 -B bench/vldb/mode_summary.py "$D/queries" "$r/pair-4.json"
python3 -B bench/vldb/test_path_producers.py
```
