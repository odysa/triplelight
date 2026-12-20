# Wave 38 · Reuse filter decisions for repeated terms

On nine generated queries, the sum of warm HTTP medians fell from
453.59 to 246.56 ms. Owned Rust fell from 453.41 to 248.25 ms and
ID results from 451.47 to 242.46 ms. The largest saving came from a
division with an error case. A simple lexical predicate was slightly
slower in both embedded modes. Three separate synthetic BSBM controls
showed an HTTP regression of 0.21 ms in total.

## Reuse a complete decision

```mermaid
flowchart TD
  subgraph Before
    A[Each row] --> B[Look up or parse numbers]
    B --> C[Evaluate arithmetic and comparison]
    C --> D[General fallback with unary map]
  end
  subgraph After
    E[Pure unary or compiled numeric pair] --> F{Entire key found}
    F -->|Yes| G[Keep or drop row]
    F -->|No| H[Evaluate including fallback and remember result]
    H --> G
    G --> I[Compact survivors in input order]
  end
```

A FILTER keeps a binding only when its effective boolean value is true.
This lets a single conjunct reuse the final keep decision even for an
expression error. The key is either one complete term ID or both IDs
used by a compiled numeric filter. Unbound values participate in the
key. A separate occupancy flag distinguishes an unused entry from a
negative decision. The table lives for one filter on one batch. It
cannot transfer a decision to another expression or snapshot.

Each lookup checks at most four neighboring slots. The cache holds up
to 8,192 entries, at most 192 KiB of slot storage for pairs on the test
host. Replacement on a miss affects work only. A separate numeric
memo stops admitting new IDs after 8,192 entries. This also reduces
the cost of unique serial numbers even when no decision repeats.
The experiment measures both changes together. The decision cache
requires at least 16 rows. With a query memory budget both caches
skip new insertions. Impure expressions keep their original evaluation
frequency. Compaction checks for cancellation every 4,096 rows.

## Results

The [generator](../bench/vldb/filters.py) enumerates 200,000 subjects
and 600,001 triples. It uses 997 different readings, three recurring
limits, a constant reference and distinct serial numbers. It computes
the nine expected counts independently in Python. All typed results
matched across all three modes and both binaries. The controls compare
against A's results on a separate generated graph.

These are A (`596cd760`) → B (`02bdd9e9`) in milliseconds on one
n2-highmem-4 boot, four Rayon threads, 6,144 MiB cache, statistics on.
ABBA starts each process fresh. After two warmups we take the median
of 13 runs per start for the generated filters and 11 for the controls,
then average the two medians for each binary. HTTP includes reading
the full response. Owned Rust includes materializing terms. IDs ends
with the ID result. Subsequent integration encapsulated compaction
in `Verdicts::retain`.

### Generated FILTER queries

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| 01-unary | 1 | 13.531 → 7.617 | 12.430 → 6.907 | 12.169 → 6.441 |
| 02-two-sided | 1 | 19.751 → 8.484 | 18.560 → 8.082 | 18.220 → 7.495 |
| 03-reference | 1 | 26.593 → 9.519 | 25.391 → 8.560 | 25.565 → 8.016 |
| 04-pairs | 1 | 28.463 → 14.091 | 27.712 → 13.609 | 28.072 → 12.942 |
| 05-unique | 1 | 73.300 → 50.103 | 73.695 → 49.745 | 73.811 → 49.232 |
| 06-unique-pairs | 1 | 86.466 → 62.484 | 86.948 → 63.046 | 85.681 → 62.935 |
| 07-lexical | 1 | 8.403 → 8.055 | 7.164 → 7.271 | 7.289 → 7.322 |
| 08-unique-text | 1 | 99.988 → 78.038 | 105.868 → 83.509 | 105.315 → 80.762 |
| 09-error | 1 | 97.099 → 8.172 | 95.639 → 7.518 | 95.351 → 7.318 |
| Sum | | 453.594 → 246.562 | 453.407 → 248.247 | 451.473 → 242.462 |

### Existing synthetic BSBM controls

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| bi_q1_factorized_tree | 10 | 5.499 → 5.890 | 4.572 → 4.248 | 4.634 → 4.309 |
| bi_q3_shared_ranges | 10 | 4.936 → 5.248 | 4.649 → 3.760 | 4.626 → 3.754 |
| bi_q4_expr_not_exists | 10 | 5.184 → 4.687 | 4.234 → 3.652 | 4.090 → 3.773 |
| Sum | | 15.619 → 15.826 | 13.456 → 11.661 | 13.350 → 11.836 |

## Reproduce

Build `triplelight` and `examples/embedded_bench` with the server
feature for each revision. Set `A` and `B` to the respective release
directories. Use a fresh `work` directory. The [raw reports](../bench/results/vldb-wave38/)
contain the binary, query and store checksums.

```sh
export RAYON_NUM_THREADS=4
python3 bench/vldb/filters.py work
"$A/triplelight" build-disk work/data.nt work/store --build-external
python3 bench/vldb/modes.py work/queries work/store work/ab.json \
  --baseline "$A" --release "$B" --runs 13
python3 bench/vldb/filters.py work --check work/ab.json
r=bench/results/vldb-wave38
python3 bench/vldb/filters.py work --check "$r/verdicts.json"
python3 bench/vldb/mode_summary.py work/queries "$r/verdicts.json"
python3 bench/vldb/modes.py synthetic:bsbm "$BSBM_STORE" work/control.json \
  --baseline "$A" --release "$B" --runs 11
python3 bench/vldb/mode_summary.py synthetic:bsbm "$r/control.json"
```
