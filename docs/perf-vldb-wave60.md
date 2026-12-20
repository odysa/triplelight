# Wave 60 · Stream N-Triples into the disk builder

The first step in loading a large compressed graph used to be a choice
between expanding it on disk and requesting a single worker. A Unix pipe
has one cursor and usually reports a length of zero. Seeking to a line
boundary on it failed. On the single-reader path that zero also disabled
the bounded table of recently interned terms.

The builder now uses one parser on a pipe and keeps the worker allowance
for constructing the orders. The automatic hint table takes at most
8 MiB in this reader. A hit still requires equality of the term. Regular
files retain size-based allocation and parallel parsing. The in-memory
query reader also avoids seeking. Size-based admission to an in-memory
disk build requires a regular file because fallback can reread its input.
The disk format is unchanged.

```mermaid
flowchart TD
  subgraph Before
    A[File or pipe] --> B{Multiple parsers?}
    B -->|Yes| C[Seek to line boundaries]
    C --> D[Pipe fails to seek]
    B -->|No| E[Zero reported bytes disable term hints]
    E --> F[Sort occurrences and build serially]
  end
  subgraph After
    G[Input] --> H{Regular file?}
    H -->|Yes| I[Existing size and shard policy]
    H -->|No| J[One reader with bounded term hints]
    J --> K[Parallel index construction within budget]
    I --> K
  end
```

## Build results

On one GCP `n2-highmem-4` boot with four vCPUs, 31 GiB RAM and a 50 GB
SSD, A is `8e96ae88` and B is `2c8b14ea`. Both were built with Rust 1.100.0
in release mode with `server`. Each row shows A → B. Each revision gets
two builds in ABBA order, each with a fresh output directory. Wall and
CPU are medians, RSS is the larger process peak. Sort input is the sum
of the parser trace's `record_bytes_to_sort` across shards. It excludes
the final permutations. All 36 builds matched the byte lengths and SHA-256
of every regular-file control output. All 36 deep checks succeeded on the
last A copy in each row. The four-order WatDiv-like files also match
[Wave 47](../bench/results/vldb-wave47/normal-watdiv.json).

| Synthetic input | Orders | Source and requested workers | Wall s | CPU s | Peak MiB | Sort input MiB |
|---|---:|---|---:|---:|---:|---:|
| BSBM prefix | 4 | regular 4 → 4 | 0.300 → 0.297 | 0.848 → 0.848 | 136.8 → 145.1 | 6.17 → 6.17 |
| BSBM prefix | 4 | pipe 1 → 1 | 1.183 → 0.518 | 1.171 → 0.507 | 210.9 → 64.9 | 77.85 → 4.57 |
| BSBM prefix | 4 | pipe 1 → 4 | 1.196 → 0.406 | 1.182 → 0.594 | 210.7 → 89.1 | 77.85 → 4.57 |
| BSBM prefix | 6 | regular 4 → 4 | 0.350 → 0.347 | 0.936 → 0.934 | 141.0 → 136.7 | 6.17 → 6.17 |
| BSBM prefix | 6 | pipe 1 → 1 | 1.284 → 0.622 | 1.262 → 0.602 | 211.0 → 65.2 | 77.85 → 4.57 |
| BSBM prefix | 6 | pipe 1 → 4 | 1.308 → 0.460 | 1.284 → 0.682 | 210.4 → 94.9 | 77.85 → 4.57 |
| WatDiv-like | 4 | regular 4 → 4 | 2.887 → 2.862 | 8.074 → 8.020 | 304.0 → 295.7 | 89.72 → 89.72 |
| WatDiv-like | 4 | pipe 1 → 1 | 10.174 → 5.252 | 10.150 → 5.231 | 268.1 → 198.4 | 641.39 → 65.32 |
| WatDiv-like | 4 | pipe 1 → 4 | 10.112 → 4.417 | 10.087 → 5.958 | 268.0 → 258.4 | 641.39 → 65.32 |

The one-worker pipe rows isolate term reuse. On the 4,291,667-row
WatDiv-like input the reader sorted 65.32 MiB of term records, down
from 641.39 MiB. Asking for four workers brought the pipe build to
4.417 s, still slower than 2.862 s with four regular-file readers.
More simultaneous writers also raised B's peak over the serial pipe.
The regular-file controls were within 1.1% in wall time. Peak RSS
increased by 8.3 MiB on the four-order BSBM prefix control.

These are warm local-file workloads using `cat` as the producer. Its
startup precedes the timer, waiting for bytes is included and producer
CPU and RSS are excluded. There is no decompression in these trials.
File hashing between trials warms the page cache. Space sampling at
100 ms adds filesystem work and can miss short peaks. Two samples per
arm give descriptive timings.

## Reproduce

Set `A` and `B` to executables built at the two revisions with
`cargo build --locked --release --features server --bin triplelight`.
Use B's [driver](../bench/vldb/storage.py) for both.
[BSBM prefix records](../bench/results/vldb-wave60/bsbm.json) and
[WatDiv-like records](../bench/results/vldb-wave60/watdiv.json)
include input, binary and output digests, CPU, RSS and per-shard traces.

```bash
export RAYON_NUM_THREADS=4
unset TRIPLELIGHT_DEDUP_TERMS TRIPLELIGHT_DEDUP_MAP_MB
python3 bench/vldb/workload.py input
head -n 524288 input/bsbm.nt > input/bsbm-524288.nt
python3 bench/vldb/storage.py "$A" "$B" input/bsbm-524288.nt bsbm.json --pipes --six-orders --sample-space-ms 100
python3 bench/vldb/storage.py "$A" "$B" input/watdiv.nt watdiv.json --pipes --sample-space-ms 100
```

For a real compressed input, enable pipeline error checking and confirm
the source digest. A decompressor that fails just after a complete row
can leave a syntactically valid prefix. Check both exit statuses before
using the output.

```bash
set -eo pipefail
gzip -dc graph.nt.gz | "$B" build-disk /dev/stdin new-base --parallel-load=4
"$B" verify new-base
```
