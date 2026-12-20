# Wave 15 · Rank values before decoding tie breakers

The shared-range query groups 1.6 million reviews and orders the products
by a numeric expression, breaking ties by IRI. End-to-end HTTP time on
the synthetic input fell from 36.61 to 19.36 ms. Comparing global term IDs
directly would give the wrong order for mixed numeric types and lexical
variants.

## Operator

```mermaid
flowchart LR
  subgraph Before
    A["Materialized rows"] --> B["One primary sort key per row"]
    B --> C["Find threshold and decode secondary keys"]
    C --> D["Stable top k"]
  end
  subgraph After
    E["Column IDs"] --> F["Histogram and 16-bit row codes"]
    F --> G["Decode distinct keys and group equal values"]
    G --> H{"Secondary key needed?"}
    H -->|no| I["Stable scatter"]
    H -->|yes| J["Decode only surviving ties"]
    J --> K["Retain at most 2k candidates"]
  end
```

For each value class, its rank is the number of rows with a strictly
better first key. A class at rank ≥ k cannot contribute a result. Every
member of a class crossing the cutoff must remain eligible. A singleton
class cannot need a tie breaker. At each pruning step a discarded row
already has k better predecessors under the full comparator, including
the original row position. Future rows cannot put it back into the
answer. OFFSET is included in k before slicing.

This path requires one or two materialized sort columns, at least 4,096
rows and k ≤ min(512, rows / 8). A projected pure expression can supply
a column. The distinct-key limit is min(4,096, rows / 8). A sample of 256
distinct initial IDs declines early. The general sort now stores keys
contiguously and retains the candidate-to-original row mapping. Working
memory budgets use the existing charged path. Input rows still occupy
memory in both plans.

## Same-boot comparison

On the same GCP `n2-highmem-4` boot as [Wave 13](perf-vldb-wave13.md),
A is `71bb4dfb` and B is `a7be7448`. Rust 1.100.0 release, four vCPUs,
31 GiB RAM, 50 GB SSD, 6,144 MiB cache and statistics enabled. Each mode
ran A, B, B, A. Each process replayed the five requests in the order below.
Each cell gives A → B in milliseconds, averaging the two fresh-process
medians of nine timed samples after two warm-ups. The first range query
also pays projection setup during warm-up. All ordered typed digests
agreed across both builds and all three modes.

| Stress case | Rows | HTTP ms | Embedded owned ms | Embedded IDs ms |
|---|---:|---:|---:|---:|
| `bi_q3_shared_ranges` | 10 | 36.61 → 19.36 | 34.49 → 18.01 | 34.89 → 18.17 |
| `range_overlap` | 10 | 36.92 → 19.47 | 35.01 → 18.18 | 35.04 → 18.04 |
| `reversed` | 20 | 37.45 → 19.49 | 34.92 → 17.79 | 34.84 → 18.17 |
| `single` | 11 | 32.50 → 16.32 | 30.29 → 14.75 | 30.18 → 14.90 |
| `product_first` | 10 | 56.60 → 51.24 | 56.16 → 51.66 | 55.21 → 51.30 |

The overlapping ranges alter the date constants. The reversed case
sorts ascending with OFFSET 50. The single-key case intentionally leaves
ties unspecified by SPARQL and checks this engine's stable input-order
policy. The product-first case uses distinct IRIs, so it exercises the
contiguous fallback. All five cases share a single query family. Their
differences do not give five independent workload-level observations.

See the [workload](../bench/vldb/workload.py), [raw samples](../bench/results/vldb-wave15/rankings.json)
and [measurement protocol](../bench/vldb/README.md#compare-http-and-embedded-rust).
Build both release directories with the benchmark example and run the
following command on the synthetic BSBM-like base.

```sh
python3 bench/vldb/modes.py synthetic:rankings stores/bsbm_w11_opt rankings.json \
  --release candidate --baseline baseline --runs 9
```
