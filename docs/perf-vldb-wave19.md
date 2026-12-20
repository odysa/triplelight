# Wave 19 · Exact lexical top-k on a term dictionary

Sorting by product IRI took 17.29 ms over HTTP, down from 50.97 ms.
When arithmetic failed for all 80,000 groups, leaving the IRI to break
the tie, the time fell from 22.60 to 5.75 ms. The two cases stress a
single sort key and a very large tie on a second key respectively.

## Selecting in ID order

```mermaid
flowchart LR
  subgraph Before
    A[Group count pairs] --> B[Hash one score per group]
    B --> C[Decode each IRI in a qualifying tie]
    C --> D[Compare and prune candidate windows]
  end
  subgraph After
    E[Group count pairs] --> F[Use pair slots as local codes]
    F --> G[Find the cutoff score by frequency]
    G --> H[Keep k smallest IRI IDs and input positions]
    H --> I[Probe prefixes of the worst retained name]
    I --> J[Merge any repairs and compare up to 2k names]
  end
```

TripleLight's unified dictionary sorts named nodes by the byte sequence
`<iri>`. SPARQL orders the IRI strings themselves. These orders can differ.
For example, `<urn:Product10>` sorts before `<urn:Product1>` in the file,
since the byte for `0` precedes the closing `>`.

For an ascending slice, retain the k smallest pairs of dictionary ID and
original input position. Decode these and let **w** be the lexically last
retained IRI. Consider an omitted name **u** that could enter the result.

1. An equal name can only have a later position than retained copies of
   the same ID. It cannot displace one of them.
2. If **u** precedes **w** and the two differ before the end of either
   string, the first differing byte puts **u** before **w** in the file
   too. All such rows were already considered ahead of **w**.
3. The remaining possibility is that **u** is a proper prefix of **w**.
   Its closing delimiter can put it later in the file only if the next
   byte in **w** precedes `>`. Every such byte starts a UTF-8 code point.

Probe those prefixes in the dictionary. When a possible omission exists,
scan eligible rows again and take up to k omitted positions in prefix
length order, breaking ties by position. This also catches later copies
of the largest retained ID when that ID names a *shorter* prefix of **w**.
Sort at most 2k candidates by the actual IRI and original position.
This bounds the number of winner terms retained. It does not bound their
individual lengths or the storage of input rows.

The [selector](../crates/triplelight-exec/src/expr/order/iri.rs) accepts a
unified dictionary and stored IRI tags only. Unsupported layouts, mixed
kinds, unbound, new delta or computed terms, descending keys, over 64
prefix probes or a worst name over 1,024 bytes keep the general paths.
The entire requested prefix including OFFSET must fit 512 positions.
The optimization applies to one ascending key or the ascending secondary
key of a cutoff class with at least 4,096 rows. Earlier qualifying classes
still receive the ordinary term comparison. Budgeted execution is unchanged.

For [shared count joins](perf-vldb-wave18.md), each score already has a
slot for the input pair. The same slots can address the frequency table
without an extra hash probe per group. Distinct slots can produce equal
numeric values or errors. These coalesce in value order **before** the
rank is computed. The general score histogram remains available when
there are many count pairs but few different scores.

## Measurements

The [first run](../bench/results/vldb-wave19/iri.json) compared
`9eb38f55` with `c8cedaba`. It exposed a single-key regression in the
embedded modes. The owned time rose from 3.70 to 4.65 ms and IDs from
3.80 to 4.79 ms. That led to reusing the count slots.

The [final run](../bench/results/vldb-wave19/ord.json) compared
`6df6f7a7` with `26233c90` on the same boot. Only compare A and B within
each run. Both binaries changed between the runs. The server peak RSS
across starts in the final run was 237.7 → 190.5 MiB.

Both runs used one GCP `n2-highmem-4` with 4 vCPUs on 2 physical cores,
31 GiB RAM, 50 GB SSD, Ubuntu 24.04, Rust 1.100.0 release, 6,144 MiB
cache and statistics enabled. The 11 variants share one synthetic
BSBM-like input, 80,000 products and 1.6 million reviews. For each API
the order was ABBA. Cells give A → B in ms, averaging two fresh-process
medians of nine timed requests after two warm-ups. HTTP includes the last
response byte. The embedded modes return owned terms or IDs. All ordered
typed results matched across both builds and all three APIs.

| Stress case | Rows | HTTP ms | Embedded owned ms | Embedded IDs ms |
|---|---:|---:|---:|---:|
| bi_q3_shared_ranges | 10 | 7.97 → 5.59 | 6.89 → 4.12 | 7.31 → 4.23 |
| range_overlap | 10 | 8.00 → 5.28 | 6.96 → 4.20 | 7.01 → 4.16 |
| reversed | 20 | 7.94 → 5.46 | 7.00 → 4.22 | 7.04 → 4.24 |
| single | 11 | 5.11 → 4.87 | 4.37 → 3.83 | 4.29 → 3.79 |
| product_first | 10 | 50.97 → 17.29 | 51.41 → 15.60 | 51.84 → 15.90 |
| sum | 10 | 13.39 → 5.58 | 12.65 → 4.39 | 12.63 → 4.33 |
| decimal | 10 | 7.99 → 5.29 | 6.97 → 4.14 | 7.09 → 4.26 |
| error | 10 | 22.60 → 5.75 | 22.65 → 4.63 | 22.75 → 4.73 |
| product | 10 | 13.36 → 5.51 | 12.69 → 4.39 | 12.89 → 4.34 |
| decimal_offset | 10 | 10.69 → 5.33 | 10.05 → 4.27 | 10.15 → 4.28 |
| having | 10 | 43.69 → 42.05 | 42.79 → 40.18 | 43.82 → 40.89 |

The stricter HAVING variant remains the slowest case. The single-key
case tests stable ties, for which SPARQL permits multiple valid orders.
These are correlated variations of one query family on a warm store.

## Reproduce

Build both revisions as in the [benchmark guide](../bench/vldb/README.md#compare-http-and-embedded-rust).
Use the candidate driver on the same immutable store.

```sh
python3 bench/vldb/modes.py synthetic:grouped-order stores/bsbm_w11_opt ord.json \
    --baseline baseline --release candidate --runs 9
```
