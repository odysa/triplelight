# Wave 20 · Large JSON responses over HTTP

A loopback client read the last byte of the 298,295,696-byte triangle
result in 489.66 ms, down from 525.50 ms. The server spent 545.63 ms of
CPU per request, down from 692.92 ms. CPU time includes work across
threads. The 833,334-row star response completed 8.35 ms sooner with
almost unchanged CPU and **30.0 MiB more peak resident memory**.

## One index per window and one buffer per HTTP frame

```mermaid
flowchart LR
  subgraph Before
    A[Multi-column IDs] --> B[Sort distinct terms and map positions]
    B --> C[Assemble rows] --> D[Copy reads to a 56 KiB chunk encoder]
  end
  subgraph After
    E[Nearby stored IDs] --> F[Count offsets and visit set bits]
    F --> G[Size rows and copy repeated suffixes]
    G --> H[Read directly into an HTTP frame up to 256 KiB]
    I[Other result windows] --> H
  end
```

For fully bound, stored multi-column IDs, the formatter considers chunks
of 512 through 65,535 cells. When the inclusive ID span is at most three
times the number of cells, a bitmap enumerates distinct IDs in ascending
order. Each 16-bit lane first counts occurrences, then indexes a span
of formatted bytes. Dictionary callbacks may arrive out of order.
Counting actual occurrences lets the output reserve its exact size even
when one row has a very large literal. Adjacent rows with an identical
tail can reuse that tail's bytes. The general formatter handles sparse
IDs, unbound cells, scratch terms and other ineligible chunks.

For chunked responses, the HTTP writer fills the payload in place,
prefixes its length and appends CRLF. It handles interrupted and short
reads. A partial socket write followed by a failure propagates the error
without retrying the whole chunk during cleanup. Completed short
responses can supply a Content-Length. A late source error still leaves
invalid, incomplete JSON even if the HTTP framing is terminated. Clients
must check the complete JSON document. HTTP/1.0 buffering and the
[windowed producer](perf-vldb-wave13.md) are unchanged.

## Paired results

Each cell gives baseline → candidate. Wall time is the mean of two
fresh-server medians of ten measured POSTs, after two warm-ups. It
includes a new connection and reading the full JSON body. CPU is the
mean process lifetime user plus system time divided by twelve requests,
including startup and warm-ups. Peak RSS is the larger of the two Linux
VmHWM values sampled before shutdown. The runner also records wait4 RSS,
which on Linux can include the Python driver's memory before exec. An
initial diagnostic used that value. The three comparisons below use the
server image measurement.

| Changes | Result | Wall ms | Server CPU ms/request | Peak RSS MiB |
|---|---|---:|---:|---:|
| [Formatter](../bench/results/vldb-wave20/full-wire.json) | Q9 | 530.98 → 519.34 | 694.78 → 555.43 | 455.23 → 429.86 |
| Formatter | Q14 | 170.81 → 175.31 | 186.52 → 176.43 | 278.72 → 284.16 |
| Formatter | C3 | 153.17 → 157.87 | 297.77 → 312.50 | 276.73 → 281.97 |
| [Framing after formatter](../bench/results/vldb-wave20/frame.json) | Q9 | 526.87 → 485.12 | 558.95 → 541.61 | 432.89 → 440.22 |
| Framing after formatter | Q14 | 170.75 → 157.65 | 177.91 → 174.54 | 270.11 → 289.48 |
| Framing after formatter | C3 | 158.82 → 146.54 | 313.31 → 297.93 | 286.77 → 305.00 |
| [Both](../bench/results/vldb-wave20/full-frame.json) | Q9 | 525.50 → 489.66 | 692.92 → 545.63 | 450.82 → 436.91 |
| Both | Q14 | 170.07 → 154.85 | 187.25 → 173.34 | 281.45 → 286.90 |
| Both | C3 | 155.88 → 147.53 | 299.56 → 298.59 | 286.70 → 316.70 |

The source revisions are `71bb4dfb` (baseline), `65aed742` (formatter)
and `5b62e9bb` (both). Each comparison used its own ABBA block on the
same GCP n2-highmem-4 boot, 4 vCPUs, 2 physical cores, 31 GiB RAM,
50 GB SSD, Ubuntu 24.04, Rust 1.100.0 release, four Rayon threads,
6,144 MiB cache and statistics disabled. The two single-column
queries Q14 and C3 use the existing formatter. Their slower wall times
in the formatter-only run illustrate why we also timed both changes
together. Two starts do not establish a small effect reliably.

The [runner](../bench/vldb/http_cost.py) checked the SHA-256 of all
432 response bodies across the three comparisons and validated the
typed multiset of each distinct body against the Wave 13 reference.
Q9 and Q14 have 1.2 million rows each. The Q14 and C3 bodies have
102,568,938 and 65,648,245 bytes respectively. These measurements use
one client draining synthetic queries to completion over loopback.
They do not measure throughput under concurrency or network backpressure.

## Reproduce

Use the [release builds and synthetic stores](../bench/vldb/README.md).
Select the two matching release executables for each comparison.
The runner and tests use Python 3.10+ on Unix.

```sh
python3 bench/vldb/test_http_cost.py
RAYON_NUM_THREADS=4 python3 bench/vldb/http_cost.py \
    baseline/triplelight candidate/triplelight 'stores/{suite}_w11_opt' \
    full-frame.json --runs 10
```
