# Separating HTTP supervision from post-cap drainage

This local experiment changes the WDBench client policy while holding
the HTTP executable and queries fixed. The [bounded-drain
protocol](crj-http-drain.md) stays opt-in. It leaves byte-cap failures
incomplete even after a successful recovery. The
[public ledger](../bench/results/crj-http-recycle/ledger.json.gz)
contains all timed attempts and a separate transfer audit. The
[offline report](../bench/results/crj-http-recycle/report.json)
rebuilds both from the fixture definition.

## Three controls

```mermaid
flowchart TD
    subgraph Before
      Q[Ordered scan] --> C[Declared frame exceeds budget]
      C --> A[Close connection and reap process]
    end
    subgraph After
      C --> B[Bounded drain]
      B -->|Incomplete or over budget| A
      B -->|Complete| R[Reap anyway]
      B -->|Complete| K[Retain process]
      A --> S[Fresh worker and cardinality check]
      R --> S
      S --> V[New connection and exact sentinel check]
      K --> V
    end
```

* `abort` uses the original worker. At the first oversized declared
  frame the reader closes the connection and the supervisor reaps the
  server. This can stop work still in progress. The server may have
  already computed or buffered part or all of the answer.
* `drain-recycle` uses the bounded reader, then explicitly reaps the
  worker even after a successful drain. It matches the process schedule
  of `abort`. Their difference includes both the extra transfer and the
  change from interrupting a response to letting it finish.
* `drain-reuse` runs the same bounded reader. On a complete response it
  keeps the worker and issues the next query over a fresh connection.
  Comparing against `drain-recycle` fixes the drain rule. The remaining
  differences include startup, teardown and any retained process state.

The timer for a request exchange begins after startup. A separate
supervisor timer includes any just-in-time launch, readiness probe and
reaping for that slot. The batch timer also includes client answer
checking and final shutdown. Each fresh HTTP process has to answer a
cardinality probe. The [existing readiness loop](../bench/vldb/wdbench/worker.py)
waits 50 ms after a refused connection. This choice can dominate process
startup for a tiny graph.

## Fixture and budgets

The [generator](../bench/vldb/wdbench/http_recycle.py) creates 12,288
triples with one unique subject and object per row. A scan in lexical
subject order produces 1,007,668 bytes. A one-binding sentinel asking
for the first subject returns 89 bytes. Its exact RDF type and value
are known by construction. Each timed worker session repeats this
same ordered pair eight times. Each of three blocks rotates the three
policies and then mirrors their order. Thus each policy starts six
sessions and receives 48 cap attempts and 48 sentinel requests.
There are no warmups. The OS page cache persists.

The query deadline is five seconds with one additional second for the
ordinary exchange. Readiness has its own ten-second limit. The server
accepts SPARQL request bodies up to 16 MiB. This fixture sends fixed,
short queries whose exact lengths and digests are recorded. The answer
checker permits 100,000 rows and 256 KiB per body in timed trials.
Draining takes at most 32 MiB of additional payload in blocks of at
most 256 KiB. A 500 ms deadline can only shorten the remaining request
timer. The crossing frame counts in full. The process has a 16 MiB cache
and 64 MiB query memory, with one Rayon thread, no statistics and no
Linux cgroup on this local host.

## Local measurements

All three policies kept 48 scans capped and verified all 48 sentinels.
Submitted and verified rates divide their respective counts by total
batch time, including startup, checking and final shutdown.

| Policy | Starts | Restarts | Batch s | Submitted/s | Verified/s | Launch s | Discard ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| Abort | 54 | 48 | 3.860 | 24.87 | 12.43 | 3.404 | 0 |
| Drain and recycle | 54 | 48 | 3.917 | 24.51 | 12.26 | 3.440 | 23.99 |
| Drain and reuse | 6 | 0 | 0.719 | 133.47 | 66.74 | 0.367 | 24.43 |

These are nearest-rank p50, p95 and p99 in milliseconds for 48
observations in each cell. With 48 observations, p99 is the maximum.

| Policy | Cap exchange | Sentinel HTTP | Sentinel with supervisor |
|---|---|---|---|
| Abort | 6.895 / 7.596 / 7.750 | 0.496 / 0.607 / 0.625 | 65.054 / 65.509 / 65.851 |
| Drain and recycle | 7.320 / 8.147 / 8.634 | 0.496 / 0.651 / 0.762 | 65.192 / 65.871 / 66.602 |
| Drain and reuse | 6.303 / 7.431 / 7.981 | 0.517 / 0.597 / 0.618 | 0.556 / 0.642 / 0.668 |

Draining and still recycling **lost time in every block** relative
to abort, 56.05 ms in aggregate. Exchange time rose by 23.01 ms and
launch time rose by 36.01 ms. Each drain arm discarded 35,785,152
additional decoded bytes. The reuse arm's median sentinel HTTP time
also rose by 0.021 ms versus abort.

Reusing after the same drain saved 3.197 s relative to draining and
recycling. Launch and readiness accounted for 3.074 s of this gap.
Against abort the batch gap was 3.141 s, including 3.038 s in launch
and readiness. The median startup was 64.50 ms under abort. For this
tiny graph a single 50 ms readiness wait costs far more than either
exchange. The high capped fraction is intentional. Extrapolation to
WDBench would need the actual startup and response size distribution,
the frequency of successful drains and the cost of deferred cancellation
under the same memory limit. This is a client supervision experiment.
It provides no evidence of an engine improvement.

## Streaming verification and cancellation

The [response meter](../bench/vldb/wdbench/http_recycle_wire.py) operates
in a separate, untimed single-client pass after worker readiness. It
wraps the Python socket's raw reader and the existing frame iterator,
then restores both. Socket counts include response headers, HTTP frame
metadata and bytes read ahead by Python. They exclude the outbound
query, TCP/IP headers, unread kernel buffers, server-side writes that
never reach Python and the readiness request. Decoded counts include
only body bytes delivered by complete frame-reader reads. They can be
smaller even on an already transmitted response. Standard cancellation
therefore cannot be credited with saving the entire unconsumed suffix.

Each row below is a single untimed measurement for the same scan with
the given limit. Both successful drain arms received the entire
ordered fixture. Socket counts vary with buffering and scheduling.

| Rows | Framing | Body B | Cap B | Abort socket B | Abort decoded B | Full drain socket B | Drained suffix B |
|---:|---|---:|---:|---:|---:|---:|---:|
| 64 | Length | 5,300 | 1,024 | 5,451 | 0 | 5,451 | 5,300 |
| 4,096 | Chunked | 335,924 | 262,144 | 294,392 | 262,144 | 336,104 | 73,780 |
| 12,288 | Chunked | 1,007,668 | 262,144 | 293,976 | 262,144 | 1,007,884 | 745,524 |

The small length-delimited response arrived in full before the reader
declined the body. For the large scan the socket difference was
713,908 bytes, smaller than the 745,524 bytes discarded. The cost of
extra server work after the client would have cancelled is unobserved.
All 15 subsequent sentinels matched their typed reference. All 12
capped audits kept the original failure status.

The audit also uses a separate 2 MiB validation cap to accept and type
each full fixture answer. It compares the canonical typed multiset digest
and the exact ordered body against an independent reconstruction from
the generated RDF. Another stress pass restricts additional discard
capacity to 2,048 bytes. This forces refusal of the crossing frame,
process termination and recovery of the sentinel on a new worker.

A bounded drain **can** check a known ordered representation as it
passes. Update a SHA-256 state for each decoded prefix and suffix
block. Require successful terminal framing, the full expected length
and a matching ordered digest. The online digest adds fixed-size state.
A well-framed but truncated JSON stream, an altered final byte or a
duplicate replacing another row fails the check. This matters because
a late serialization error can leave a terminal HTTP chunk after an
incomplete JSON document. The audit compares aborted prefixes only
against the same prefix of the fixture. No partial stream earns
answer credit.

This check depends on a trusted exact representation. An arbitrary
SPARQL result can reorder variables, rows and JSON members while
preserving the same typed bag. General semantic verification would
need streaming JSON validation, RDF term normalization and a
duplicate-preserving comparison with a trusted result. The existing
caps and canonical verifier remain unchanged. The timed trials hash
only accepted answers. The untimed streaming digest has no effect on
their worker decisions.

## Reproduce

The server source is `b976e39c1092ae508e293434f39f8eff5c3e8d83`.
The local experimental checkout added only benchmark and documentation
files before this run. Compilation used Rust 1.100.0 and the locked
release profile on macOS arm64. The server executable's SHA-256 is
checked before and after capture. An initial launch without the
`server` feature failed before the first query. The measured binary
was rebuilt with that feature. All three policies used the same
executable. Timings come from a shared development machine without
CPU pinning. Fresh captures will have different clock readings.

The first two commands below only replay published data. To collect
fresh data, set `server_tree` to a source checkout at the server revision,
`CARGO_TARGET_DIR` to a new build directory and `ledger` to a fresh file.

```sh
w=bench/vldb/wdbench
r=bench/results/crj-http-recycle
python3 -B "$w/http_recycle_report.py" "$r/ledger.json.gz" --verify "$r/report.json"
python3 -B -m unittest discover -s "$w" -p 'test_http_recycle.py'

export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1 CARGO_TARGET_DIR
nice -n 18 cargo build --manifest-path "$server_tree/Cargo.toml" --locked \
    --release --bin triplelight --features server
nice -n 18 python3 -B "$w/http_recycle.py" "$CARGO_TARGET_DIR/release/triplelight" "$ledger"
python3 -B "$w/http_recycle_report.py" "$ledger"
WDBENCH_HTTP="$CARGO_TARGET_DIR/release/triplelight" python3 -B -m unittest discover \
    -s "$w" -p 'test_http_drain*.py'
```

The independent checker enforces slot order, mirrored blocks, startup
counts, supervisor and inner clocks, every accepted typed digest,
discard budgets and forced-recycle behavior. The fault tests additionally
cover blocked reads, malformed frames, worker death and late OOM
accounting.
