# Wave 18 · Rank groups before constructing results

On a synthetic query that compares the review counts of two periods,
HTTP latency fell from 20.54 to 8.69 ms. The embedded API returned the
same ten owned rows in 6.53 ms, down from 19.04 ms. The input contains
80,000 products and 1.6 million reviews. Many products share their pair
of counts.

## From groups to a bounded result

```mermaid
flowchart LR
  subgraph Before
    A[Shared grouped counts] --> B[Full row for every matched group]
    B --> C[Evaluate the numeric alias on each row] --> D[Stable top k]
  end
  subgraph After
    E[Shared grouped counts] --> F[Group ID and count-pair slot]
    F --> G[Evaluate the score once per memoized pair]
    G --> H[Stable top k over slots and group IDs]
    H --> I[Full rows for the winning groups]
  end
```

For each joined group let l and r be its two counts. A deterministic
numeric expression over only those counts has the same RDF result for
every occurrence of the pair (l, r), including an expression error.
The operator fills a reusable row with the counts and calls the same
expression evaluator as the general plan. It interns the result or keeps
the unbound ID. The group key and the position of the pair stay in input
order. The [value rank operator](perf-vldb-wave15.md) breaks ties using the
group term if requested, and finally by input position. A high-cardinality
score column can still use the general comparison sort. Only the selected
groups need independent solution rows.

The memo table admits 4,096 pairs. A new pair after that limit gets an
individual tuple. Group metadata, exceptional tuples, sort scratch and
interned scores can still grow with group count. Reserving space from
the input upper bound avoids repeated growth on dense input, with an
initial reservation capped at 131,072 groups (2 MiB on a 64-bit target).
The full result slice, including OFFSET, must fit in 512 rows. A working
memory budget, a nonnumeric or volatile expression, a different secondary
key, a nontrivial HAVING or an alias that is not fresh keeps the general
execution path. Positive count checks are redundant for matching groups
of this inner join. The tests compare both dense and sparse plans to
general grouping on nine query variants each.

## Same-boot measurements

The [first experiment](../bench/results/vldb-wave18/screen.json) compared
`a7be7448` to `4a1d4e0a`. The HTTP high-water mark went from 221.8 to
296.6 MiB. The first implementation kept two counts and the score in
every group record even when it reused the score computation. This
motivated sharing the whole tuple and bounding the initial reservation.

The [second experiment](../bench/results/vldb-wave18/projection.json)
below compares `098bc56e` to `9eb38f55`. The maximum observed HTTP server
RSS across the two runs of each build was 229.4 → 232.7 MiB. Both
experiments used the same GCP `n2-highmem-4` boot, four vCPUs on two
physical cores, 31 GiB RAM, 50 GB SSD, Ubuntu 24.04, Rust 1.100.0 release,
6,144 MiB cache and statistics enabled. Both binaries changed between
experiments. Each comparison is within one ABBA sequence for each mode.

Each cell gives A → B in milliseconds, averaging two fresh-process
medians of nine timed samples after two warm-ups. Every ordered typed
digest agreed across both builds and all three modes.

| Stress case | Rows | HTTP ms | Embedded owned ms | Embedded IDs ms |
|---|---:|---:|---:|---:|
| bi_q3_shared_ranges | 10 | 20.54 → 8.69 | 19.04 → 6.53 | 18.67 → 6.25 |
| range_overlap | 10 | 20.87 → 8.54 | 19.01 → 6.51 | 18.61 → 6.42 |
| reversed | 20 | 20.54 → 8.53 | 18.85 → 6.57 | 18.64 → 6.49 |
| single | 11 | 17.17 → 5.54 | 15.32 → 3.81 | 15.23 → 3.77 |
| product_first | 10 | 51.39 → 52.55 | 54.67 → 48.76 | 54.74 → 49.25 |
| sum | 10 | 25.48 → 13.99 | 23.38 → 11.98 | 23.05 → 12.04 |
| decimal | 10 | 46.25 → 8.49 | 43.74 → 6.43 | 43.55 → 6.34 |
| error | 10 | 36.30 → 23.56 | 35.05 → 21.86 | 34.76 → 21.57 |
| product | 10 | 25.74 → 13.98 | 23.75 → 12.34 | 23.31 → 11.95 |
| decimal_offset | 10 | 34.57 → 11.21 | 32.52 → 9.42 | 32.08 → 9.36 |
| having | 10 | 46.35 → 44.34 | 43.16 → 42.36 | 42.59 → 42.55 |

The decimal division and deliberate division-by-zero variants test
numeric precision and unbound results. The latter leaves a large group
of ties for the IRI comparator. The product-first and stricter HAVING
controls decline this optimization. Product-first HTTP latency increased
by 1.16 ms. The single-key query checks the engine's stable tie order.
SPARQL permits other orders for those ties. All queries are variants of
one family, so their timings are correlated.

## Reproduce

Follow the [HTTP and embedded instructions](../bench/vldb/README.md#compare-http-and-embedded-rust)
to build both releases. Run the candidate's driver on the synthetic
BSBM-like store using the [shared definitions](../bench/vldb/workload.py).

```sh
python3 bench/vldb/modes.py synthetic:grouped-order stores/bsbm_w11_opt projection.json \
  --baseline baseline --release candidate --runs 9
```
