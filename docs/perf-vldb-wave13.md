# Wave 13 · Ordered triangle joins and large result sets

On the 1.2 million row triangle stress test, the time to produce IDs fell
from 156 to 36 ms. Building owned terms took 601 → 186 ms including execution.
Draining all 298 MB of SPARQL JSON over loopback took 845 → 528 ms. Most of
the end-to-end time is now outside the join.

## Execution changes

```mermaid
flowchart TB
  subgraph Before
    A["Seek each trie at every level"] --> B["Solution IDs"]
    B --> C["Decode terms row by row"]
    B --> D["Format window then write then repeat"]
  end
  subgraph After
    E["Scan smallest oriented edge"] --> F["Intersect bounded neighborhoods in order"]
    G["Unary filters"] --> F
    F --> H["Solution IDs"]
    H --> I["Decode batches in dictionary order and scatter"]
    H --> J["Format next JSON window"]
    J -->|rendezvous| K["Drain current window to HTTP"]
  end
```

For each seed pair `(a,b)` the valid third IDs are the intersection of its
two trailing adjacency lists, restricted by the unary constraints. Scanning
in the original variable order and concatenating contiguous slices preserves
the traversal order as well as row multiplicity. Work is split at 512 pairs.
The plan requires a smallest seed relation with at most 1,048,576 rows and a
trailing relation at least four times larger. Bounded unary bitmaps occupy up
to 8 MiB each. A selective endpoint can make a late label probe cheaper.
Hubs above 4,096 IDs retain the general intersection path. A separate
optimization intersects short unary stars using their exact prefix counts.

For owned results, workers resolve batches of 4,096 rows, keeping positions
for unsorted dictionary callbacks, scratch terms and unbound cells. HTTP
and owned decoding are separate consumers. A multi-window HTTP response
uses one extra producer thread and a zero-capacity channel. It formats the
first window before sending headers, then the writer drains one window while
the next is prepared. An unbounded socket stall holds at most two formatted
windows, each with at most 131,072 rows. This limits rows, **not bytes**.
Large literals can still be expensive. The executor still materializes
solution IDs. The vendored HTTP server uses 56 KiB chunks on streams of
unknown length. These HTTP changes apply to builds using this repository's
dependency patch.

## Matched measurements

A is `aeb55b45`, the previous candidate, and B is `71bb4dfb`. The A binaries,
queries, manifests, boot and all seven typed answers match
[Wave 12](perf-vldb-wave12.md). Rust 1.100.0, GCP `n2-highmem-4`, four vCPUs,
31 GiB RAM, 50 GB SSD, 6,144 MiB configured cache, statistics enabled.
Each cell shows A → B in milliseconds. Run order per suite and mode is
A, B, B, A. Each number is the mean of two fresh-process medians after
two warm-ups, five samples per process. HTTP includes the final byte.
Embedded measurements include parsing and planning, consume all returned
rows and time destruction separately. Answer checks are outside the timers.

| Synthetic stress case | Rows | HTTP ms | Embedded owned ms | Embedded IDs ms |
|---|---:|---:|---:|---:|
| `bi_q1_factorized_tree` | 10 | 6.30 → 6.47 | 4.65 → 4.24 | 4.59 → 4.49 |
| `bi_q3_shared_ranges` | 10 | 36.57 → 37.18 | 36.16 → 34.52 | 35.80 → 35.23 |
| `bi_q4_expr_not_exists` | 10 | 5.31 → 5.26 | 3.86 → 3.88 | 4.06 → 4.24 |
| `lubm_q9_triangle_wcoj` | 1,200,000 | 845.41 → 527.51 | 600.77 → 185.74 | 156.19 → 36.06 |
| `lubm_q14_large_scan` | 1,200,000 | 244.83 → 162.02 | 99.67 → 53.77 | 10.22 → 9.92 |
| `lubm_agg_dept_score` | 10 | 2.97 → 2.98 | 1.78 → 1.80 | 1.79 → 1.74 |
| `watdiv_c3_star_center` | 833,334 | 208.61 → 152.22 | 118.07 → 81.91 | 56.12 → 52.93 |
| Sum of medians | | 1,350.00 → 893.63 | 864.95 → 365.85 | 268.77 → 144.61 |

The sum weights each query once and is dominated by three large outputs.
Some smaller queries are slightly slower, including the range query over
HTTP. Two starts per revision do not establish statistical significance.
The four small aggregates exercise common paths outside the new join.

See the [runner](../bench/vldb/README.md#compare-http-and-embedded-rust)
and raw samples for [BSBM-like](../bench/results/vldb-wave13/bsbm.json),
[LUBM-like](../bench/results/vldb-wave13/lubm.json) and
[WatDiv-like](../bench/results/vldb-wave13/watdiv.json) data.

## Separate HTTP experiments

These two comparisons start from `f5a5cf15`, with statistics disabled.
The [triangle](../bench/results/vldb-wave13/triangle.json) trial used
`919525e3` and the [HTTP](../bench/results/vldb-wave13/http.json) trial
used `99f2f403`. They predate the independent multiway leapfrog fix.
Each typed digest matches the corrected combined run above. The same
ABBA protocol applies. These changes interact, so the times cannot be
added to estimate the total effect. The triangle run preceded the late
label gate. Neither trial isolates owned materialization.

| Change | Query | HTTP ms |
|---|---|---:|
| triangle | `lubm_q9_triangle_wcoj` | 827.92 → 728.14 |
| http | `lubm_q9_triangle_wcoj` | 849.73 → 659.28 |
| http | `lubm_q14_large_scan` | 235.83 → 163.99 |
| http | `watdiv_c3_star_center` | 202.04 → 154.42 |

Build each server revision with `cargo build --locked --release --features server --bin triplelight`.
Use the current harness and replace the binary and store paths as needed.

```sh
python3 bench/vldb/paired.py ./base ./triangle 'stores/{suite}_w11_opt' triangle.json \
  --only lubm_q9_triangle_wcoj
python3 bench/vldb/paired.py ./base ./http 'stores/{suite}_w11_opt' http.json \
  --only lubm_q9_triangle_wcoj lubm_q14_large_scan watdiv_c3_star_center
```
