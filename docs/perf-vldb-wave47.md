# Wave 47 · Build a dictionary beyond 100 million terms

The original external loader rejected a scratch dictionary larger
than 100 million records even if the writer had just produced it.
The WDBench HDT alone has 364,803,889 source codes across its four
sections. The changes here make larger dictionaries possible and
keep sort records narrow. The small controls measure the cost of the
new checks. They do not establish a general latency gain.

```mermaid
flowchart TD
  subgraph Before
    A[Stage terms in destination] --> B[Check fixed record ceiling]
    B --> C[Rescan to discover kind offsets]
    C --> D[Read kinds in ID order]
    D --> E[28-bit compact ordinal or wide triples]
  end
  subgraph After
    F[Write private scratch and count distinct terms] --> G[Record exact ranges by term kind]
    G --> H[Check independent count and replay each range]
    H --> I[29-bit compact ordinal or wide triples]
    I --> J[Publish canonical indexes]
  end
```

## Invariants

* Private scratch keeps transient records away from caller-owned files.
  Colliding destination names still fail without overwriting them.
* The writer counts distinct terms, records byte extents as it emits
  each contiguous term kind and checks the header against the writer
  count and available bytes. Replay validates extent boundaries,
  lengths and IDs. A damaged length may not cross into another range.
* Three tag bits suffice for the four base term tags. Big-endian
  keys preserve term order with 29 ordinal bits. A compact triple
  occupies 12 bytes. More than 536,870,912 terms select 24-byte triples.
  The on-disk index format stays the same.

## Same-boot controls

One n2-highmem-4, release builds with Rust 1.100.0 and four Rayon
threads. Times are medians in seconds of two fresh builds per arm,
in ABBA order. All 108 builds and 108 deep verifications completed.
Each build used a new destination. The four checks after each group
all read the same last-A store. The harness checks every output file
by length and SHA-256. Digests agreed across variants for each input
and order count. The low-memory arm uses four orders with 65 MiB on
unique and 128 MiB elsewhere. The memory setting is advisory.

The unique input has 4.3 million unique subject and object pairs.
The other three inputs are the synthetic development fixtures.
The [reports](../bench/results/vldb-wave47) retain every build and
verification, including CPU time, RSS and sampled filesystem use.

| Comparison | Four | Low memory | Six |
|---|---:|---:|---:|
| Unique, original → checked count | 6.462 → 6.575 | 7.218 → 7.455 | 6.471 → 6.733 |
| Unique, checked count → private scratch | 6.548 → 6.546 | 7.432 → 7.423 | 6.714 → 6.696 |
| Unique, private scratch → wider ordinal | 6.526 → 6.555 | 7.428 → 7.435 | 6.715 → 6.772 |
| Unique, wider ordinal → recorded ranges | 6.596 → 6.458 | 7.451 → 7.270 | 6.790 → 6.741 |
| Unique, original → wider ordinal | 6.321 → 6.663 | 7.155 → 7.643 | 6.464 → 6.714 |
| Unique, original → final | 6.322 → 6.471 | 7.187 → 7.312 | 6.498 → 6.633 |
| BSBM-like, original → final | 5.734 → 5.732 | 6.631 → 6.692 | 6.675 → 6.739 |
| LUBM-like, original → final | 8.448 → 8.408 | 9.637 → 9.665 | 9.487 → 9.434 |
| WatDiv-like, original → final | 3.042 → 3.067 | 3.393 → 3.432 | 3.475 → 3.491 |

Recorded ranges recovered part of the initial regression. Direct
four-order unique changed by +2.4%. The other direct four-order
comparisons were within 1% in either direction. With only two starts
per arm these differences are descriptive. The final-versus-original
rows are independent comparisons. Do not multiply intermediate ratios.

## Reproduce

The executable labels are `runs` (`204bb5ae`), `countlimit`
(`ff019ad3`), `private` (`bc73ce49`), `wdbase` (`36b7097c`) and
`assign` (`b0e0025c`). Use each named pair for the correspondingly
named JSON file. `unique.json` compares runs to wdbase. The other
`normal-*` reports compare runs to assign on the same synthetic
inputs as [Wave 14](perf-vldb-wave14.md).

```sh
export RAYON_NUM_THREADS=4
python3 -B bench/vldb/build_ordered.py "$work/unique.nt" --pattern unique
python3 -B bench/vldb/storage.py "$A" "$B" "$work/unique.nt" "$report" \
  --six-orders --low-memory 65 --sample-space-ms 100
```

For the three normal inputs replace the input path and set
`--low-memory 128`. Build each CLI with `cargo build --locked --release
--features server --bin triplelight --example embedded_bench`.
