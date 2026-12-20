# Wave 30 — Keep snapshot capabilities through the CLI and server

A CLI file server could return a directional RDF literal with a SPARQL
1.1 header. The same query on the concrete snapshot had the correct 1.2
announcement. A hand-written forwarding layer implemented only some
optional methods, so the server saw a default negative answer to
`has_rdf12_terms`. That also hid optional facilities such as text
candidates and decomposing triple terms.

```mermaid
flowchart LR
  subgraph Before
    A[CLI command] --> B[Partial Snapshot and Dictionary forwarding]
    B --> C[Memory or disk]
    D[HTTP media type] --> E[Independent JSON framing]
  end
  subgraph After
    F[CLI command] --> G[Choose concrete snapshot once]
    G --> H[Execute with native methods]
    H --> I[JSON writer selects header and media type together]
  end
```

The backend enum now owns the chosen store. A single match at query,
explain or server startup passes the concrete type into the executor.
Future optional trait methods automatically reach the command. The
JSON writer selects one version from the snapshot and any computed
terms. Both collected and streaming HTTP replies use the same media
type decision. The read-only and writable commands also share the
default port lookup when flags follow the store path directly.

The [regression tests](../tests/cli/server_stream.rs) start file and
disk servers with RDF 1.2 enabled. They cover ordinary and directional
literals, eager tracing and normal streaming. They check the JSON version,
literal direction and HTTP Content-Type. Run them with the following
command.

```sh
cargo test --locked --features server,async,rdf-12 --test cli server_stream
```

## Cost and controls

[Raw measurements](../bench/results/vldb-wave30/) compare `05de8020`
(w20) with `e23652cb` (native) on one x86-64 n2-highmem-4 boot. These
are release builds with the server feature and the default RDF version.
The port fix came later. Version behavior is covered by the separate
RDF 1.2 tests. No change to embedded execution is proposed here.

The server executable grew from 20,103,472 to 22,107,504 bytes
(10.0%). Both concrete snapshot types now instantiate the query code.
Totals on the generated graphs changed little. Synthetic shared ranges
rose from 4.445 to 5.096 ms and the department aggregate rose from
2.412 to 2.998 ms. Two starts per version leave substantial uncertainty
on small requests. This is a correctness fix with a measurable binary
size cost. The data do not support a general latency improvement.

All 34 generated results match the [Wave 22](perf-vldb-wave22.md)
snapshots, query hashes and typed answers. The seven synthetic typed
answers match the [Wave 16](perf-vldb-wave16.md) controls. HTTP measures
through the last JSON byte on loopback. Each cell gives milliseconds
before → after, averaging two process medians per binary in ABBA order
with statistics ready, a 6144 MiB cache, two warmups and eleven timed
requests per query. Sum counts each file once, including the repeated
LUBM texts. Reproduce with [modes.py](../bench/vldb/modes.py) on
`bench/lubm` and `bench/watdiv` with `--modes http --runs 11`.
Use [paired.py](../bench/vldb/paired.py) with `--small --stats --runs 11`
on the synthetic stores.

| Synthetic query | Rows | HTTP ms |
|---|---:|---:|
| bi_q1_factorized_tree | 10 | 5.491 → 5.820 |
| bi_q3_shared_ranges | 10 | 4.445 → 5.096 |
| bi_q4_expr_not_exists | 10 | 5.051 → 5.155 |
| tree_CA | 10 | 5.358 → 5.333 |
| range_overlap | 10 | 4.418 → 4.943 |
| anti_type31 | 10 | 3.242 → 3.171 |
| lubm_agg_dept_score | 10 | 2.412 → 2.998 |

### lubm

| Query | Rows | http |
|---|---:|---:|
| q1 | 4 | 0.453 → 0.460 |
| q10 | 4 | 0.402 → 0.432 |
| q11 | 10 | 0.414 → 0.472 |
| q12 | 125 | 0.782 → 0.812 |
| q13 | 265 | 0.728 → 0.669 |
| q14 | 795,970 | 107.814 → 110.738 |
| q2 | 264 | 8.415 → 8.537 |
| q3 | 6 | 0.477 → 0.413 |
| q4 | 10 | 0.538 → 0.525 |
| q5 | 532 | 0.558 → 0.540 |
| q6 | 795,970 | 110.804 → 105.775 |
| q7 | 59 | 0.533 → 0.581 |
| q8 | 5,916 | 7.515 → 6.990 |
| q9 | 4,462 | 21.368 → 21.406 |
| Sum | | 260.801 → 258.351 |

### watdiv

| Query | Rows | http |
|---|---:|---:|
| C1 | 11 | 2.220 → 2.407 |
| C2 | 3 | 3.706 → 3.903 |
| C3 | 400,734 | 28.344 → 27.984 |
| F1 | 0 | 0.685 → 0.652 |
| F2 | 17 | 0.788 → 0.783 |
| F3 | 163 | 1.114 → 1.079 |
| F4 | 8 | 0.664 → 0.646 |
| F5 | 57 | 0.955 → 0.855 |
| L1 | 5 | 0.561 → 0.540 |
| L2 | 16 | 0.873 → 0.762 |
| L3 | 60 | 0.538 → 0.515 |
| L4 | 51 | 0.613 → 0.600 |
| L5 | 32 | 0.579 → 0.609 |
| S1 | 9 | 0.702 → 0.736 |
| S2 | 12 | 0.764 → 0.824 |
| S3 | 0 | 1.035 → 1.073 |
| S4 | 0 | 1.137 → 1.161 |
| S5 | 0 | 0.829 → 0.839 |
| S6 | 21 | 0.713 → 0.789 |
| S7 | 0 | 0.450 → 0.454 |
| Sum | | 47.271 → 47.213 |
