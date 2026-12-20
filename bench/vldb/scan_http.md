# HTTP scan latency and resident memory

Build both release binaries with the server feature and the same Rust toolchain, allocator, build flags and features. Run from the repository root on Linux or macOS. Each start uses an immutable bare disk base, a 6,144 MiB cache, statistics off and fresh HTTP/1.1 connections on loopback. The order within each block is baseline, candidate, candidate, baseline.

## Reproduce the experiment

```sh
python3 bench/vldb/test_scan_http.py
python3 bench/vldb/scan_http.py "$A" "$B" smoke.json --smoke --large-drains --hold-ms 30
python3 bench/vldb/scan_http.py "$A" "$B" six.json --smoke --smoke-orders 6 --large-drains --hold-ms 30
RAYON_NUM_THREADS=4 python3 -u bench/vldb/scan_http.py "$A" "$B" scans.json \
  --lubm "$uba100_base" --blocks 2 --warm 1 --hold-ms 250 --large-drains
```

The smoke fixture builds 20,006 triples in a temporary directory using the baseline binary. One Rayon worker makes an 8,192-row window, so each query spans windows. Smoke checks result types, exact response bytes and process cleanup. Its small responses can fit in kernel buffers. Use the full dataset to measure backpressure.

The full experiment expects the four-order base built from normalized UBA 1.7 LUBM100 N-Triples, seed 0, with ontology header subjects under `file:///lubm/`. Run `sha256sum "$source"` on Linux and check the input against `SOURCE` in [scan_oracle.py](scan_oracle.py). Pass the directory containing `MANIFEST`, outside a writable store. Disable tracing and run without other clients.

| Query | Rows | Body bytes |
| --- | ---: | ---: |
| [Q14](../lubm/q14.rq) | 795,970 | 75,718,524 |
| `SELECT ?s ?o { ?s a ?o }` | 2,310,694 | 432,812,698 |
| `SELECT ?s ?p ?o { ?s ?p ?o }` | 13,409,395 | 3,413,522,073 |

Omit `--large-drains` to keep Q14 complete drains and all three stalled-reader tests. With the full command above, each query has 16 measured drains plus one reference drain, about 62 GiB of total response bodies transferred in memory. No response files are written. Allow room for one server's cache, result buffers and allocator, plus the driver's untimed Q14 JSON parse. A 12 GiB machine provides headroom. The two wider checks hash the response in 1 MiB reads. The result JSON contains every sample, binary hashes, query hashes, manifest hash, order and process settings.

## Independent validation

Recreate the pinned digests directly from the normalized source with an external byte-order sort. The optional regeneration takes a few GiB of temporary disk space. An existing empty directory on a fast disk works well.

```sh
set -o pipefail
LC_ALL=C sort --parallel=1 -S 384M -T "$scratch" -u "$source" | python3 bench/vldb/scan_oracle.py
```

The source has unescaped IRIs and simple literal objects. Removing duplicate lines produces the graph. In this four-order base the lexical order of these lines agrees with SPO. Restricting to RDF type gives the same subject/object order as PSO with the predicate fixed. Restricting that subset to the undergraduate class gives POS order with predicate and object fixed. The script independently writes compact JSON into three running SHA-256 digests. The exact byte checks intentionally depend on this dataset, these permutations and this wire spelling. SPARQL permits other orders for these queries.

Before timing each query, a disposable baseline process provides a typed, ordered `LIMIT 64` response. Every measured response must begin with those bindings in the same order. Every enabled full query also has a reference drain. Its size and SHA-256 must agree with the independently generated full response. Q14 additionally passes the typed multiset check from `run_queries.canonical`. Smoke uses typed answers derived from the generated triples, then checks every full body against its corresponding reference. The six-order builder can assign IDs in a different order.

## Reading the measurements

- `first_body_ms` starts before the new connection and ends when the client obtains its first body byte. It includes header handling. Each `full` start retains the first request in `samples[0]` and subsequent requests in order. Server startup precedes the request clock. Reference drains warm the OS cache, so first requests are process-cold.
- `drain_ms` ends after reading the final body byte and verifying the closing delimiter. It includes incremental hashing and client overhead, which can limit throughput. Compare like-for-like runs within this harness.
- Each `stall` start requests a 4 KiB receive buffer and stops reading after the checked 64-row prefix for `--hold-ms`. The driver samples current server RSS before closing the socket, then checks a new ASK request. Socket buffer sizes vary by OS. The ASK verifies service availability. The Rust disconnect test separately verifies worker completion, snapshot release and reopening the store lock.
- Linux reports current `VmRSS` at the stall and server-image `VmHWM` for the peak. macOS reports `ps` RSS and `wait4` peak. CPU covers the server lifetime including startup and all requests, including ASK on a stalled start. The RSS includes cache pages, dictionary storage, snapshots, runtime and allocator overhead.
- With no explicit timeout or query memory budget, a simple large default-graph projection can retain one window of result IDs and a partial input batch while the writer overlaps up to two JSON windows. Literal lengths affect byte usage. This is a row bound on result processing. The server still holds its read snapshot until the request ends. HTTP/1.0 and explicit identity transfer can require the HTTP library to buffer unknown-length bodies. Joins, modifiers, repeated variables, named graphs, entailment, tracing and explicit query limits keep their usual evaluation paths.
