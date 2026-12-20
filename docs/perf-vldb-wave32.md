# Wave 32 — Return the first rows of a large SELECT during its index scan

A loopback HTTP client received the first body byte of the 13,409,395-row
LUBM scan in 6.45 ms, down from 858.14 ms on a fresh process. A separate
client that paused after 64 rows left 146.60 MiB resident on the server
instead of 1,127.95 MiB. Draining and hashing all 3,413,522,073 bytes
still took 10.34 s. These numbers measure different parts of a response.

[Raw reports](../bench/results/vldb-wave32/) ·
[Reproduction and reference bytes](../bench/vldb/scan_http.md) ·
[Independent generator](../bench/vldb/scan_oracle.py)

## Where the memory went

```mermaid
flowchart LR
  subgraph Before
    A[Scan] --> B[All projected IDs] --> C[JSON windows] --> D[Socket]
  end
  subgraph After
    E[Exact prefix count] --> F[Scan 4096 rows]
    F --> G[Decode and validate first window] --> H[Send status and body]
    I[Next bounded window] --> J[Format column runs] --> H
    H -->|Reader makes progress| I
  end
```

For a single triple pattern with unique variables, every matching triple
produces exactly one row. If the projected variables come directly from
the index, the server can retain the snapshot and the projection recipe.
It decodes one 4,096-row window before committing a successful status. Later
windows contain two chunks per worker, capped at 131,072 rows. The producer
hands each window to the reader through a zero-capacity channel. A scan
error before the first body yields a server error. A later failure withholds
the JSON trailer. Disconnecting the consumer releases the blocked producer.

The eligibility check excludes repeated variables, filters, slices,
ordering, DISTINCT, explicit datasets, triple-term patterns, memory budgets,
interrupts and tracing. The result must exceed a normal output window.
The number of live rows is bounded. Very long literals can still expand into
large buffers, and a slow consumer can retain a snapshot during compaction.

The second change formats sparse, fully bound chunks of two or three
columns. Sort positions at which each column changes, merge those short
lists for one dictionary lookup, and share a formatted fragment between
positions containing the same term. Use 16-bit positions only when
all codes fit. The dense formatter retains priority. This also applies to
eligible chunks of eagerly executed joins.

## Measurements

Use the [LUBM100 source](perf-vldb-wave22.md) with the documented normalization.
The query set contains q14 (795,970 students), types (2,310,694 type
triples) and all triples. The [HTTP driver](../bench/vldb/scan_http.py)
ran with `--large-drains --blocks 2 --warm 1 --hold-ms 250` on one
x86-64 n2-highmem-4 boot, four workers, 6144 MiB cache, statistics off.
The first comparison is `05de8020` → `6d909170`. The second reuses the
middle binary and compares it with `edb3b75c`. Each table has its own
baseline. Later integration with the RDF version fix and opt-in writer
isolation is outside these timings.

Each number is the median of four fresh processes in two ABBA blocks.
First-byte and full-drain times include a new connection. Fresh means the
first request after starting a server, warm means the following request.
The OS page cache stays populated. Full drains include incremental SHA-256
and all 96 measured bodies across the two comparisons have their expected
sizes and wire hashes. CPU is whole-process user plus system time per full
request, including startup. Peak is process high-water RSS over full
drains. Held is current RSS in a separate experiment sampled after a
250 ms pause with a small receive buffer and 64 checked rows. The final
column measures an ASK after closing that connection. These loopback
experiments include client CPU and kernel buffering.

The first change has its largest effect on first bytes and retained memory.
In the second comparison, CPU per full three-column request falls from
7.47 to 6.62 s, while the warm drain remains near 10 s. The warm first byte
for types regresses from 2.27 to 3.34 ms. Avoid inferring changes in network
throughput from differences in server CPU.

### scan

| Query | First fresh ms | First warm ms | Fresh drain ms | Warm drain ms | CPU ms | Peak MiB | Held MiB | Next ASK ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| q14 | 28.54 → 4.95 | 9.56 → 1.61 | 313.98 → 306.81 | 230.17 → 217.45 | 367.04 → 366.67 | 285.70 → 268.27 | 99.48 → 78.15 | 0.76 → 0.85 |
| types | 98.97 → 5.63 | 58.75 → 2.25 | 1,465.06 → 1,403.58 | 1,305.82 → 1,259.24 | 1,160.96 → 1,149.59 | 567.71 → 461.85 | 211.54 → 100.14 | 0.81 → 0.82 |
| all | 858.14 → 6.45 | 478.88 → 2.02 | 10,945.03 → 10,339.08 | 10,493.35 → 10,052.97 | 7,586.93 → 7,451.16 | 1,629.41 → 928.92 | 1,127.95 → 146.60 | 0.78 → 0.70 |

### sparser

| Query | First fresh ms | First warm ms | Fresh drain ms | Warm drain ms | CPU ms | Peak MiB | Held MiB | Next ASK ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| q14 | 4.92 → 5.01 | 1.99 → 1.70 | 300.18 → 300.73 | 219.84 → 217.27 | 368.01 → 366.81 | 269.22 → 269.38 | 75.06 → 75.40 | 1.02 → 0.94 |
| types | 5.48 → 5.00 | 2.27 → 3.34 | 1,406.89 → 1,382.98 | 1,262.72 → 1,251.34 | 1,175.28 → 1,017.90 | 463.95 → 458.11 | 100.13 → 103.35 | 0.84 → 0.83 |
| all | 6.44 → 6.40 | 2.38 → 1.50 | 10,380.43 → 10,239.89 | 10,041.33 → 10,064.08 | 7,474.86 → 6,616.68 | 933.90 → 900.24 | 146.65 → 129.55 | 0.70 → 0.62 |

## Generated query controls

These separate HTTP measurements compare the first and last binaries.
Statistics are ready and query bodies are validated outside timing with
the [Wave 22](perf-vldb-wave22.md) typed answers. Each cell gives warm
milliseconds averaged over two process medians per version in ABBA order,
with two warmups and seven timed executions per query. All 34 answers
agree. LUBM repeats q1 as q10 and q6 as q14. Five WatDiv answers are
empty. The WatDiv sum changes little.

### lubm

| Query | Rows | http |
|---|---:|---:|
| q1 | 4 | 0.540 → 0.466 |
| q10 | 4 | 0.386 → 0.411 |
| q11 | 10 | 0.411 → 0.414 |
| q12 | 125 | 0.786 → 0.750 |
| q13 | 265 | 0.721 → 0.812 |
| q14 | 795,970 | 107.295 → 101.780 |
| q2 | 264 | 8.335 → 8.287 |
| q3 | 6 | 0.458 → 0.470 |
| q4 | 10 | 0.546 → 0.536 |
| q5 | 532 | 0.583 → 0.586 |
| q6 | 795,970 | 107.056 → 99.983 |
| q7 | 59 | 0.591 → 0.555 |
| q8 | 5,916 | 7.298 → 6.858 |
| q9 | 4,462 | 21.419 → 21.278 |
| Sum | | 256.425 → 243.184 |

### watdiv

| Query | Rows | http |
|---|---:|---:|
| C1 | 11 | 2.449 → 2.700 |
| C2 | 3 | 4.026 → 4.000 |
| C3 | 400,734 | 27.758 → 27.508 |
| F1 | 0 | 0.685 → 0.676 |
| F2 | 17 | 0.865 → 0.828 |
| F3 | 163 | 1.128 → 1.252 |
| F4 | 8 | 0.668 → 0.656 |
| F5 | 57 | 0.981 → 1.065 |
| L1 | 5 | 0.535 → 0.558 |
| L2 | 16 | 0.874 → 0.836 |
| L3 | 60 | 0.554 → 0.533 |
| L4 | 51 | 0.622 → 0.579 |
| L5 | 32 | 0.600 → 0.585 |
| S1 | 9 | 0.728 → 0.710 |
| S2 | 12 | 0.774 → 0.767 |
| S3 | 0 | 1.032 → 1.062 |
| S4 | 0 | 1.192 → 1.223 |
| S5 | 0 | 0.862 → 0.914 |
| S6 | 21 | 0.751 → 0.737 |
| S7 | 0 | 0.483 → 0.416 |
| Sum | | 47.567 → 47.606 |
