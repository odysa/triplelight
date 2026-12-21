# Embedded closed-loop COUNT worker

Use the dedicated `burst` feature. The shared-store worker is intended for
small SELECT results such as one-row counts. It keeps each accepted result
alive until all clients have finished.

```sh
cargo +1.100.0 build --release --locked \
    --manifest-path bench/vldb/wdbench/Cargo.toml \
    --features burst --bin wdbench-burst

wdbench-burst burst-v1 ids BASE 1024 60 512 1 4096 4 10 spill
```

The positional arguments are fixed.

```text
wdbench-burst burst-v1 MODE BASE CACHE_MIB TIMEOUT_SECONDS MEMORY_MIB MAX_ROWS MAX_BYTES CLIENTS ITERATIONS POLICY
```

| Field | Meaning |
| --- | --- |
| `MODE` | `ids` for raw identifier execution or `owned` for public owned RDF terms |
| `BASE` | Read-only store path opened once as a shared `DiskSnapshot` |
| `CACHE_MIB` | Process decoded-index cache setting |
| `TIMEOUT_SECONDS` | Per-request cooperative timeout, fractional seconds permitted |
| `MEMORY_MIB` | Reservation budget per request |
| `MAX_ROWS` | Largest accepted row count per result |
| `MAX_BYTES` | Largest accepted serialized body per result |
| `CLIENTS` | 1 or 4 concurrent threads |
| `ITERATIONS` | Positive number of requests per client |
| `POLICY` | `spill` uses the regular worker’s spilling budget, `strict` disables scratch runs |

The process prints `ready TRIPLES\n` and flushes. Verify the count before
sending requests. Each subsequent UTF-8 line is **one burst**, a single
SELECT repeated identically by every client. Send the next line after
reading all frames for the current one. EOF closes the worker.

```text
burst N MAKESPAN_NS\n
CLIENT ITER STATUS NS ROWS BYTES\n
<exactly BYTES body bytes>
```

The first line occurs once per burst. Read the header and length-delimited
body exactly `N = CLIENTS × ITERATIONS` times, in zero-based client-major
then iteration order. The notation `\n` denotes one LF byte. There is
no separator after the body. Successful `ok` frames carry SPARQL Results
JSON. Every other frame has zero body bytes. `oversized_rows` and
`oversized_bytes` keep the original row count. Remaining failures
`timeout`, `memory_limit`, `unsupported`, `syntax`, `storage_error`,
`unexpected_result` and `error` have zero rows. A failed call still
occupies its iteration and clients continue. Treat malformed headers,
missing frames and nonzero process exits as incomplete trials. Preserve
failures separately from latency distributions of successful calls.

## Relationship to the existing worker

The single-request workers remain available with their existing protocols.

```text
one request       → query and consume → serialize → verify → next request
one burst         → start barrier
                    ├─ client 0 → query and consume × iterations ─┐
                    ├─ client 1 → query and consume × iterations ─┤
                    ├─ client 2 → query and consume × iterations ─┤
                    └─ client 3 → query and consume × iterations ─┘
                    latest finish → serialize all results → verify each frame
```

## Clock boundaries

The driver preallocates sample buffers and waits until all clients are
ready at a common release barrier. Threads share the same read-only snapshot
and caches. A client starts the next request as soon as the previous one
returns. Each request gets a fresh interrupt and memory budget.

* `NS` measures one `query_with` and consumption of every result row.
  The `ids` clock visits ID rows. The `owned` clock includes term
  materialization. These boundaries follow `wdbench-ids` and `wdbench-owned`.
* `MAKESPAN_NS` runs from immediately before barrier release through the
  latest call end. It includes inter-request bookkeeping, contention,
  scheduling and budget setup. Thread creation and join tail are excluded.
* All serialization, ID decoding for JSON, body-size checks, protocol I/O
  and external signature checks happen after the timed interval. Validate
  every returned answer. A late decoding failure still makes a failed call.
* Report successful verified requests per second using the common makespan
  as denominator. Include failures in completion rates. A client clock sum
  may be smaller than the makespan. Adding multiple clients' durations
  double-counts overlap.

A separate outer process deadline and memory limit remain necessary.
The cooperative timeout cannot bound scheduler delay, cleanup or final
serialization. The per-request budget excludes retained result vectors,
response encoding, shared caches and worker overhead. The owned serializer
materializes a string before applying the byte cap. Use the same query,
thread count, cache state, worker environment and storage variant in paired
arms. Record the Rayon thread count separately from the client count.
