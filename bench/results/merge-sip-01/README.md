# When can a merge join skip compressed PSO blocks?

An 8,192-row driving side can touch almost every block of its partner or leave large gaps.
We varied the degree distribution while keeping the graph size, answer count and response
size fixed. The experimental filter helped on the skewed layout. It made some dense queries
slower even when the storage reader declined to filter. **The filter stays off by default.**

## What changed

The driver passes sorted subject IDs to a read-only snapshot. The predicate–subject–object
(PSO) index already has the last triple of each compressed block in memory. Projecting those
fences onto (predicate, subject) lets the reader bound the possible blocks for each key.
The join still compares the decoded rows and preserves multiplicities. This is a form of
sideways information passing. It needs neither another on-disk index nor a filter built
from the entire data set.

```mermaid
flowchart LR
  D[Sorted subjects] --> Q{Eligible disk merge?}
  Q -->|No| R[Scan original PSO range]
  Q -->|Yes| M[Mark possible blocks using projected last keys]
  M -->|Less than half skipped or outside budget| R
  M -->|Accepted| S[Read marked blocks in order and clip endpoints]
  R --> E[Exact merge and emit all matches]
  S --> E
```

For any match in block *i*, its key lies between the projected last keys of blocks
*i − 1* and *i*, inclusive. The first block has no lower fence. For each requested key,
keep every equal fence and the first greater fence if it exists. A greater fence can
still end a continuation of the same subject. Union these intervals in a 512-byte
mask. A skipped block cannot contain a requested key. Some retained blocks can have
no matches. Endpoint clipping can even leave an empty final block. A selected read
error terminates the scan. Skipped blocks are never checked for corruption.

All ordered merges now check for cancellation before opening a stream,
including when filtering is off. Plan logging can maintain counters even when
only EXPLAIN displays them.

The reader bounds a request to 4,096 logical blocks and declines short or poorly
separated spans. A snapshot without this access path or an overlay touching the
predicate uses the ordinary range. EXPLAIN counts accepted logical selections.
These counters exclude preliminary probes, declined scans and device cache behavior.
The fixed mask and ordinary output batches are outside exact query budget accounting.

## Findings

Each percentage is the change in **summed time** from switch off to switch on in one
candidate binary, over 24 measurements per cell. Negative values mean faster.
The last two columns give the HTTP repeat maximum on the skewed layout.
At this sample size nearest-rank p99 is the maximum.

| Acquisition | Rust ID first | Rust ID repeat | HTTP first | HTTP repeat | HTTP p99 off | HTTP p99 on |
|---|---:|---:|---:|---:|---:|---:|
| [Original](RESULTS.md) | −28.15% | −34.77% | −10.01% | −0.59% | 4.633 ms | 6.308 ms |
| [Rerun](REPEAT.md) | −27.20% | −36.88% | −6.71% | −6.62% | 4.371 ms | 4.394 ms |

Each run verified all 864 responses. Rust ID time fell in every skewed block.
On dense data, repeat ID time rose 3.12% and 4.23%. Repeat HTTP time rose
2.61% and 1.92%. Six of the eight dense or mixed totals changed direction
between acquisitions. The original skew HTTP repeat comparison reversed under
some block omissions. Timing alone cannot establish a benefit on real workloads.

The figures plot ratios of summed times, with **smaller values favoring the numerator**.
Each mark in the right of a cell represents one matched call. The three columns
reuse observations. The first isolates build differences with the switch off,
the second compares the switch in one build, and the last compares against the
historical control. Each acquisition stands on its own.

![Original block pairs by Rust ID and HTTP, comparing each of three arms](paired.svg)

![Separate rerun with rebuilt snapshots and the same workers](repeat-paired.svg)

[Call summaries](calls.tsv) give p50, p95, p99, sums and active queries per second.
[Worker summaries](workers.tsv) include startup, process lifetime, CPU, peak RSS and
whole-session throughput. A worker serves both passes. Peak RSS is the largest
single-worker reading across the six blocks. Active throughput divides 24 calls by
the sum of their primary clocks. Session throughput divides 48 by six complete
worker lifetimes in seconds. Neither metric is a concurrent load test.

## Design and limitations

- Each of three 196,608-triple graphs has 32,768 subjects. The partner predicate
  has 163,840 rows. Each stripe of 512 subjects has either degree five everywhere
  or one hub of degree 2,049 and 511 others of degree one. Mixture alternates
  four stripes of each kind. Each query takes one quarter of each stripe,
  rotating the selection to balance hub assignments over four queries.
  Each body has 40,960 result rows and 3,645,492 bytes. Terms differ by layout.
- A rank-based generator and Apache Jena ARQ 4.3.2 agreed on all 12 typed
  answer bags before timing. Post-run verification compared complete result
  bodies with the expected bags, including duplicates. The public ledger retains
  hashes. A [fresh acquisition](reproduce/README.md) exercises both independent
  references and all answer bytes.
- Each acquisition used the same four worker executables and 24 identical
  image components. There were 18 qualification workers, 36 separate CLI
  EXPLAIN calls, then 108 timed workers. For each API and layout, six blocks
  exhaust the orders of the three arms. In each worker the four rotating
  phases execute twice in the same order. Both passes share an OS page
  cache with setup and earlier workers. There was no eviction.
- The control is commit `ff111150f650718953599a82632e45ea6893259e`.
  The candidate applies the PSO scan changes to that revision. The published
  version adds test coverage. Only the fence arm sets `TL_MERGE_SIP=fence`.
  The Rust clock ends at return of the ID result, before typed export. HTTP uses
  a fresh loopback connection per request through the last response byte.
  Both interfaces still save full bodies. The HTTP worker answers a startup
  count before the eight scheduled requests.
- Both panels ran on a 64 GiB Apple M1 Max with one Rayon worker per process.
  There was no dedicated core isolation. File-system event processing was active,
  and the rerun preflight saw transient indexing activity. The two panels
  share a machine and protocol. Timing variation and order effects remain.
  Block omissions are descriptive. They give no confidence guarantee.
- Separate EXPLAIN runs indicated 384 logical blocks skipped on skew. Dense
  and mixture declined. Those runs cannot establish how many timed requests
  activated the filter or how many physical bytes reached storage. Separate
  regression tests exercise read counters, delta overlays, pagination,
  selected and skipped corruption, and one- and four-thread plans.

## Check the evidence

Run `bash bench/results/merge-sip-01/check.sh` from the repository root with
Python 3.12. It checks the manifest, exercises synthetic controls, regenerates
both figures in memory and compares both tables. [Replay instructions](REPLAY.md)
explain how to recover the paired per-block and per-position reports.
The public check does not require the engines or the original host.
The [acquisition protocol](reproduce/README.md) lists separate build and run
instructions and the limits of the original provenance.
