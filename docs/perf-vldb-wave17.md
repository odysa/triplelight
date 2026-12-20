# Wave 17 · Multiplicities for dense stars

For a query that returns only the center of a star, the engine can often
skip the leaf values. The center appears once for each combination of
matching leaves. On the synthetic WatDiv-like graph, the HTTP request for
833,334 center bindings took 114.06 ms, down from 160.23 ms. Counting them
took 10.13 ms, down from 68.82 ms. This is one controlled query family.

## When a degree is enough

```mermaid
flowchart LR
  subgraph Before
    A["Scan the rarest edge"] --> B["Probe each remaining edge per center"]
    B --> C["Count or emit repeated centers"]
  end
  subgraph After
    D["Validate independent leaves and estimate spans"] --> E{"Dense outgoing star?"}
    E -->|yes| F["Scan each distinct predicate once into byte degrees"]
    F --> G["Multiply on the common ID interval"]
    G --> H["Count or emit repeated centers"]
    E -->|no| I{"Large and provably disjoint?"}
    I -->|yes| J["Empty"]
    I -->|no| K["Ordinary star plan"]
  end
```

Fix a center binding s. Each participating triple pattern has a constant
predicate and its own free leaf. Its possible leaf bindings form a finite
set. Their Cartesian product has size ∏ᵢ degreeᵢ(s). A missing edge contributes
zero. Two independent uses of the same predicate contribute the square of
its degree, so the scan is shared and both factors remain. DISTINCT needs
one copy precisely when the product is positive. The executor adds the
products with overflow checks and visits the center interval in order.
A repeated leaf variable would break independence and is ineligible.

The operator accepts two through eight outgoing edges with a smallest
input of at least 16,384 rows and a largest input at most four times
larger. Total edges across distinct predicates are capped at 2²⁴.
The first run and cumulative mean fanout must be at most eight. At each
batch boundary at least half the subject span must be populated. A degree
above 255 or a sparse interval declines the plan. Eight byte-sized factors
fit in a u64. The degree vectors use at most two bytes per distinct input
edge, 32 MiB in all. Worker product buffers, result storage and any scans
that decline partway are additional costs. A query with a memory budget
keeps the previous execution path for the dense case.

For large general stars, including inbound edges, two sweeps of successor
lookups can certify emptiness. Start at zero. Each smallest center at or
above the current bound is a lower bound on every common center. If a
lookup runs out, no common center exists. Otherwise the ordinary join
still checks membership. No arithmetic successor is needed and an exact
endpoint survives. Derived single-key orders that could require a full
regroup are skipped in this check.

## Same-boot measurement

A is `098bc56e` and B is `4f860a5f` on a single GCP `n2-highmem-4` boot,
four vCPUs on two physical cores, 31 GiB RAM, 50 GB SSD, Ubuntu 24.04 and
Rust 1.100.0 release. Statistics were enabled with a 6,144 MiB cache.
Each mode ran A, B, B, A. Cells show A → B in milliseconds, the mean
of two fresh-process medians of nine samples after two warm-ups. Server
peak RSS across the HTTP sequences was 271.9 → 254.8 MiB.

| Query | Result rows | HTTP ms | Embedded owned ms | Embedded IDs ms |
|---|---:|---:|---:|---:|
| 01-bag | 833334 | 160.23 → 114.06 | 84.66 → 41.55 | 55.23 → 12.19 |
| 02-distinct | 500000 | 98.63 → 59.98 | 68.85 → 28.23 | 50.73 → 10.52 |
| 03-count | 1 | 68.82 → 10.13 | 71.08 → 8.77 | 71.01 → 8.91 |
| 04-count-distinct | 1 | 68.91 → 10.40 | 70.96 → 8.67 | 71.04 → 8.60 |
| 05-repeated | 1 | 75.64 → 10.36 | 79.03 → 9.06 | 78.94 → 8.69 |
| 06-sparse | 1 | 4.20 → 4.20 | 2.14 → 2.05 | 1.91 → 2.03 |
| 07-disjoint | 1 | 57.28 → 0.50 | 59.36 → 0.04 | 59.19 → 0.03 |

The [generator and independent oracle](../bench/vldb/degree.py) compute
the expected typed answers directly from the data generator's user IDs.
The first two queries return a bag and its distinct centers. The scalar
counts are 833,334, 500,000, 1,250,002, 2,668 and 0. All seven typed
digests matched on both builds in all three modes. The sparse City0 query
keeps the selective path. Its embedded ID time rose by 0.12 ms in this
run. The 65,648,245-byte bag response still costs much more to serve than
to compute in ID space.

In the [earlier screen](../bench/results/vldb-wave17/screen.json)
(`71bb4dfb` → `0c245828`, seven timed samples per process), the mixed
disjoint star had no emptiness check and HTTP time rose from 57.23 to
63.50 ms. That observation motivated the successor check. Both revisions
changed between the screen and [the final pair](../bench/results/vldb-wave17/stars.json).
Only compare A against B within each file.

## Reproduce

Build both releases and the Rust example as in the
[three-mode protocol](../bench/vldb/README.md#compare-http-and-embedded-rust).
Use the synthetic `watdiv.nt` from `workload.py` to build the immutable base.
Use an empty query directory.

```sh
python3 bench/vldb/degree.py stars
python3 bench/vldb/modes.py stars stores/watdiv_w11_opt stars.json \
  --release candidate --baseline baseline --runs 9
python3 bench/vldb/degree.py stars --check stars.json
```
