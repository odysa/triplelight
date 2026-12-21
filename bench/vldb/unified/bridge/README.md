# SPARQL over one experimental relation

This standalone benchmark crate attaches a `production::contract::Index`
to the regular TripleLight executor. It does not define a new archive.
The caller chooses the architecture, opens its own immutable image and
pays that cost once. Every answer comes from that relation and the exact
dictionary used to create its IDs.

## Boundary

Before, one native snapshot supplied both kinds of data.

```mermaid
flowchart LR
    Q[SPARQL] --> S[DiskSnapshot]
    S --> D[Term dictionary]
    S --> P[Native permutation files]
```

After, only terms cross from the native store. The two-file directory
and the receipt can be transferred to a machine with no original store.

```mermaid
flowchart LR
    T[MANIFEST and dictionary.unified] --> V[Terms]
    E[Verified production dump receipt] --> V
    I[Single candidate Index] -->|complete SPO check| V
    Q[TripleLight executor] --> B[Bridge]
    B -->|lookup and resolve| V
    B -->|range count seek| I
```

1. Export a verified native graph with the sibling `production-dump`.
   Preserve the returned JSON receipt and its headerless little-endian
   SPO stream. Copy only `MANIFEST` and `dictionary.unified` into a
   separate immutable directory. Keep the receipt outside it.
2. Build and open the candidate against exactly those IDs. In the driver
   use `production::contract` for both the candidate and this crate.
   Pass the owned index, stripped directory and trusted receipt to
   `bridge::Bridge::open(index, directory, &receipt)`.
3. Use `triplelight::exec::query_with(&bridge, text, &options)`.
   One bridge can serve multiple threads. Each cursor has private state.
   Opening verifies dictionary identity, size and digest, the manifest
   layout, and a complete strictly increasing, nonzero SPO scan against
   the exported count and digest. This can warm both sources. Charge
   verification separately and never label that state a cold cache.

Only currently supported unified RDFSNAP4/6 default graphs are eligible.
Additional files, named datasets, newer RDF 1.2 captures, mismatched ID
streams and unrecognized receipts fail before serving. No mutation or
native index fallback is available. The common contract is infallible
after opening. A worker failure or panic must invalidate that run. Startup
checks cannot establish correctness of a candidate's other five orders.
Exercise the independent index contract suite for those.

## Resuming a bounded scan

A pull cursor passes the requested prefix and inclusive lower bound
directly to the ordered callback. It stops at 4,096 rows. For a last key
`K` and fixed width `p`, partition the remaining keys according to the
first position `j >= p` at which they differ from `K`. Each part has fixed
prefix `K[..j]` and lower bound `K[j] + 1`. Drop the part on overflow.
Visit larger `j` first, as those keys match `K` longer and therefore sort
earlier. The parts are disjoint and exhaust every strict successor.
The first free coordinate either increases or stays equal to one that
already met the initial bound. Repeating this step across ties and MAX
keeps both the prefix and the lower bound.

Each cursor holds three ranges and builds one batch of up to 98,304
logical ID bytes at a time. The consumer controls the lifetime of handed
off batches. Every full page adds at most three index visits. There is
no guarantee those visits are inexpensive. A candidate sorting a full
range before honoring a stop can repeat that sort for every page.
Counterexamples matter when comparing navigation designs.

## Accounting and refusals

- `startup()` reports candidate work for the complete SPO check.
  `with_diagnostics()` opts into cumulative cross-request atomic totals.
  Read `totals()` only at quiescent boundaries for attribution. The
  uninterrupted timing path leaves diagnostics off.
- `traffic` includes the candidate's reported reads, decoded triples,
  sorted and buffered positions across all calls, including resumes.
  `metered()` indicates whether all four fields are accounted for.
  Treat unmetered fields as unknown. Callback unwinds record work already
  reported. `streamed` counts accepted range callbacks. `batched` and
  `page_capacity_bytes` count handed-off rows and cumulative capacity of
  their columns. None of these is peak memory, RSS or physical disk I/O.
  Track process RSS and scratch separately. Candidate allocations and
  batch buffers are outside the executor's query reservation.
- `dictionary_trace()` exposes the optional process-wide term cache
  counters. Keep instrumentation out of timed comparisons.
- Counts, seeks and visits dispatch to the candidate directly. Invalid
  ordering, duplicates within a visit, invalid prefix/range, overrun after
  a stop and impossible counts surface as errors. The generic index has
  no resident-frame or zero-copy guarantee. It may implement intersection
  by materializing an unbounded input. The bridge declines these optional
  paths before output. `refused_tails` records attempted multi-list
  intersections. Execution can still join using ordinary probes and scans.
- Normal executor cancellation polls apply. An individual index call may
  buffer or sort before its first callback. A supervising process must
  enforce hard time and RSS limits for those cases.

## Reproduction

From this directory run `cargo test --locked --all-targets`, followed by

```sh
TL_ADAPTIVE=all TL_SHARED_POS=share TL_CRJ=paired \
  cargo test --locked --test sparql -- --nocapture
```

The fixture first records typed native answers for 17 SPARQL queries on
8,219 triples. It removes its original native store and source before
attaching a deliberately slow single-SPO reader which charges every
derived order. Tests compare complete result bags, check witness
multiplicities by hand, exercise all six ordered scans, run concurrent
queries, interrupt execution and inspect a fresh worker's paired CRJ trace.
The synthetic reader validates the adapter. It is not a competitor result.

## Embedded workers

`bridge::run_ids(&bridge, &limits, input, output)` and
`bridge::run_owned(&bridge, &limits, input, output)` accept `BufRead`
and `Write`. Supply a `bridge::Limits` with `timeout`, `memory_bytes`,
`max_rows` and `max_bytes`. The WDBench framing is a `ready <triples>`
line followed by one `<status> <engine_ns> <rows> <body_bytes>` line
per single-line SELECT. Only success has a body, exactly the advertised
number of SPARQL JSON bytes. Preserve every other status, including the
explicit `unexpected_result` for non-SELECT forms. Use the full embedded
query interface or HTTP to evaluate other forms.

Each clock starts just before `query_with`. The ID clock includes consuming
each ID row. The owned clock includes term materialization and consuming
each row of owned terms. Both stop before validation serialization.
A row limit failure still reports the known count. The ID serializer uses
a bounded sink. The native owned serializer constructs the complete string
before checking the byte ceiling. Charge its full wall time and peak
process memory, including serialization, separately from engine time.
Use the same allocator and supervisor limits in all worker binaries.

For a separate serial diagnostic pass open with `.with_diagnostics()`.
The functions `run_ids_measured` and `run_owned_measured` take a fifth
`Write` argument. They emit one JSON line at request zero and one after
each query, including errors. Subtract successive cumulative counters.
The `startup` field repeats the opening cost and is never a query delta.
Enable the native `TL_MEMORY_LOG` with an existing empty file to record
the matching per-request executor reservations and spills. These
diagnostics require no HTTP tracing. Keep both disabled in timed runs.

## Loopback HTTP

`bridge::serve(bridge, port, timeout, memory_mib)` consumes the verified
snapshot in a dedicated worker process. It invokes the repository's
existing read-only `serve` implementation and the same patched tiny-http
as the main executable. Loading resolves to that snapshot alone.
No path from the caller selects the update server. This benchmark
accepts only an unset `TRIPLELIGHT_HOST` or exactly `127.0.0.1`.
Use an unused nonzero port, positive timeout and memory limit, and
a private `TRIPLELIGHT_SCRATCH_DIR` for the native stale-spill sweeper.
An inability to bind fails the process as in the native CLI.

Match `--no-stats` across the native controls. The transport uses one
worker per available CPU with the ordinary HTTP query memory and timeout
checks. Keep native block cache tracing disabled in this transport.
Its counters are blind to the experimental relation and the standalone
dictionary. Validate the same requests with the serial embedded
diagnostic path. Do not substitute its timings for HTTP latency.

The loopback integration test compares all native reference responses,
a separate 8,201-row scan and a four-triple CONSTRUCT. It exercises
concurrent requests, attempts updates via both routes and verifies the
absence of the inserted triple. In the forced shared/adaptive run it also
checks that the disk reference used actual POS donor references. The
paired CRJ trace comes from a fresh process with no native permutations.

For optional path-probe retention see [budgeted successor intervals](windows.md).
