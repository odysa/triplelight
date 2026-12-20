# Wave 40 · Format CSV and TSV directly from IDs

The 1.2 million row synthetic LUBM triangle needed 568 ms for CSV and
573 ms for TSV over loopback HTTP. The previous implementation took
1,107 ms and 1,095 ms respectively. All 168 responses matched
independently reconstructed bytes, including both warmups per start.

## What the writer spends

```mermaid
flowchart LR
  subgraph Before
    A[Solution IDs] --> B[Decode owned result] --> C[Format every cell]
  end
  subgraph After
    D[Solution IDs] --> E[Group positions in a batch]
    E --> F[Format distinct terms]
    F --> G[Copy fields in row order]
  end
```

The writer keeps a byte span for each cell so a dictionary batch can
return terms in any order. Parallel batches join in projection and row
order. Both writers share the same escaping and field formatting rules
with the owned API. Tests cover empty fields and projections, scratch
IDs, duplicates, quotes, tabs, embedded newlines and RDF 1.2 terms.
Failures during dictionary reads discard the partially assembled
response. CSV and TSV still build the complete response in memory.
The server retains checked decoding for requests under a time or
memory limit. The shell can also use this writer.

## Full response times

These are A (`05de8020`) → B (`296c5dc7`). The final integration with
the server's other response paths came after these runs. The [raw
samples](../bench/results/vldb-wave40/formats.json) include all start
medians, wire hashes and measured bytes.

| Workload | Rows | Format | Bytes | HTTP ms | Server CPU ms | Peak MiB |
|---|---:|---|---:|---:|---:|---:|
| LUBM Q14 | 795970 | CSV | 51839379 | 191.03 → 122.29 | 315.82 → 224.10 | 588.72 → 533.48 |
| LUBM Q14 | 795970 | TSV | 52635349 | 183.12 → 124.27 | 306.26 → 204.37 | 591.20 → 526.00 |
| WatDiv C3 | 400734 | CSV | 18782991 | 67.71 → 29.12 | 118.91 → 64.24 | 271.51 → 249.58 |
| WatDiv C3 | 400734 | TSV | 19183725 | 62.91 → 30.51 | 115.39 → 65.45 | 279.52 → 233.56 |
| Synthetic Q9 | 1200000 | CSV | 192695647 | 1107.17 → 568.19 | 1703.12 → 851.40 | 1296.46 → 939.03 |
| Synthetic Q9 | 1200000 | TSV | 198695649 | 1095.34 → 573.20 | 1702.03 → 824.65 | 1327.22 → 958.11 |

Q14 uses UBA LUBM100 and C3 uses WatDiv SF100. Q9 is a generated
triangle with many repeated IDs. All three project bound IRIs.
Quoted literals, unbound values and directional strings have correctness
tests only. These timings do not predict performance for literal-heavy
or budgeted queries.

On one x86-64 n2-highmem-4 boot, four Rayon threads, statistics off
and a 6,144 MiB cache, we ran ABBA for each format on each store.
The [driver](../bench/vldb/delimited_http.py) starts a new server for
each letter, sends two warmups and takes five timed samples. HTTP is
the mean of two process medians, from opening a new loopback connection
through receiving the last body byte. CPU is the mean server lifetime
CPU cost per request, including startup and warmups. Peak is the larger
server high water mark across both starts. The client checks response
headers and SHA-256 outside the interval.

An untimed JSON request to A must match a pinned typed result bag.
Python then derives both wire digests in that response's row order.
Although these SELECTs have no ORDER BY, the check requires every
subsequent response to preserve that exact order. This tests formatting
against a checked baseline. CSV on its own would discard term type
information.

## Reproduce

Build the release server at each revision. Supply the same immutable
stores as in the report. The Python client needs several GiB for the
largest untimed JSON answer.

```sh
RAYON_NUM_THREADS=4 python3 bench/vldb/delimited_http.py \
  "$A/triplelight" "$B/triplelight" formats.json \
  --uba100 "$UBA" --watdiv100 "$WATDIV" --synthetic-lubm "$TRIANGLE" --runs 5
```
