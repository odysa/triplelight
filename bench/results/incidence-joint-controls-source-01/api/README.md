# Joint-degree SPARQL controls on the stock TripleLight APIs

This private correctness driver exercises the same 159 requests on a
persistent embedded Rust IDs worker and a read-only loopback HTTP server.
It performs 318 scheduled exchanges plus explicit readiness checks. Its
input is exclusively the synthetic graph from the sealed jointqueries1298
kit. There is no option to open a preexisting graph or contact a supplied
network address.

The purpose is to test answer semantics and document which ordinary plans
execute these controls. Neither worker is given a degree histogram. Trace
overhead, single observations and the fixed order rule out performance
claims. This comparison does not establish that a new operator activated.

## Prerequisites

Use a quiet trusted POSIX host, Python 3.12 or newer, an existing server
build of `triplelight` and the Rust `wdbench-ids` bridge. The contract
matches the coarsesnap1258 source tree, including
`bench/vldb/wdbench/src/main.rs` and `src/bin/{server,triplelight}.rs`.
The incidence-capable pair is suitable. The environment disables all
opt-in stores by supplying a small fixed set of variables. Retain the
exact build inputs and executable digests independently. A binary hash
alone cannot establish which sources produced the executable.

Keep both kits byte-identical. KIT pins this directory's `SHA256SUMS`.
Q identifies the original jointqueries1298 kit whose manifest digest is
`3f407eabf46913994dee6df688cc58bd2cf29538c390392af5645f3f94a33ccd`.
This driver uses only the synthetic generator, frozen fixtures and scalar
oracle. It never invokes the separate corpus reporting command.

```bash
set -euo pipefail
umask 077
K="$D/checkpoints/jointapi1312"
Q="$D/checkpoints/jointqueries1298"
ctl=(python3.12 -IBS -Werror "$K/driver.py" --kit "$KIT" --queries "$Q")
"${ctl[@]}" check
```

The check uses in-memory byte streams and synthetic receipts. It verifies
success and refusal paths, worker framing, empty results, non-integer
values, tampering, the listener marker, activation traces and the entire
318-position replay. It launches no worker and does not create a socket.

## One fresh acquisition and independent replay

Set HTTP and IDS to local executable paths and HTTP_SHA and IDS_SHA to
their trusted lowercase SHA-256 values. OUT must be a fresh path under a
private existing parent. Provide the optional digest of an externally held
build receipt through BUILD_PIN. Use identical anchors in every command.

```bash
pins=(--http-sha "$HTTP_SHA" --ids-sha "$IDS_SHA")
if [[ -n "${BUILD_PIN:-}" ]]; then pins+=(--build-pin "$BUILD_PIN"); fi
status=0
"${ctl[@]}" run "${pins[@]}" --ids "$IDS" --http "$HTTP" --out "$OUT" \
  2>&1 | tee "$OUT.run.txt" || status=$?
SEAL=$(awk '$1=="SEALED"{print $2}' "$OUT.run.txt")
test -n "$SEAL"
"${ctl[@]}" verify "${pins[@]}" --evidence "$OUT/evidence" --seal "$SEAL"
exit "$status"
```

Record the printed registration and evidence pins independently. A return
code of one with a valid seal and a summary reporting `accepted=false` is
a preserved negative result. An exception or missing seal provides no
approval. Inspect the retained prefix before attempting a new run in a
different directory. Never retry individual requests or reuse an output.

The offline verifier needs the two frozen source kits, the sealed
`evidence` directory and the trusted pins. Verification rechecks the full
inventory, replays request and reply framing, derives verdicts and verifies
every report byte. It needs no binary, database or live process. The
optional export writes exact successful-transport bodies to fresh
`ids` and `http` directories for the original scalar checker. A malformed
successful response remains in the export. An engine error has no
successful result file.

```bash
"${ctl[@]}" export "${pins[@]}" --evidence "$OUT/evidence" --seal "$SEAL" --out "$EXPORTED"
python3.12 -IBS -Werror "$Q/verify.py" --pin "$QUERY_KIT" compare "$EXPORTED/ids" "$IDS_CHECK"
python3.12 -IBS -Werror "$Q/verify.py" --pin "$QUERY_KIT" compare "$EXPORTED/http" "$HTTP_CHECK"
```

QUERY_KIT is the jointqueries1298 manifest digest above. The comparison
and export commands preserve the reports before returning nonzero on an
unsuccessful trial. In that case run each audit independently.

## Controls and failure accounting

1. The driver copies the 192 frozen N-Triples records into the new
   workspace. A serial `build-disk --orders=4` produces the stock dictionary
   and indexes, followed by `triplelight verify`. The six file names, lengths,
   content hashes and file identities are checked after build, verification
   and each worker. The expected RDF set contains 191 triples. Native
   executables are hashed before and after acquisition.
2. The IDs process must announce `ready 191`. It receives the exact query
   bytes plus one line terminator and returns a bounded header and payload.
   The bridge reports elapsed ID execution time before serialization.
3. The controller reserves an OS-selected port on 127.0.0.1 and releases it
   immediately before launching `serve --disk --no-stats`. It requires the
   exact read-only loopback startup line before sending a POST. The
   readiness query counts all triples and must return the typed integer
   191. Each later request uses a fresh direct IPv4 connection to that
   port. This check assumes an isolated host and exclusive access to the
   working directory. The port reservation cannot be transferred atomically
   to the stock server.
4. Both workers receive the same synthetic request order with plan tracing,
   64 MiB cache, 128 MiB query memory, a 12-second engine timeout and
   two seconds of client grace. The event envelope also bounds startup,
   worker lifetime and response size. Child CPU and regular-file limits
   are applied independently. These limits do not measure or hard-cap
   process RSS.
5. An error with valid framing remains a recorded outcome and the next
   query is attempted. This includes unsupported syntax, memory and time
   refusals. HTTP 503 has several possible causes. It stays HTTP 503.
   A failed readiness check, transport fault, broken framing or hard
   client timeout stops the affected stream. Remaining positions are
   unissued. If the store is still intact, the independent second API may
   run after a first API failure.
6. Only a single correctly typed XSD integer equal to the original
   enumeration passes. Empty predicates still require a bound zero.
   Zero solution rows, an unbound variable, a decimal with the same digits,
   a floating value or a malformed integer never earn credit. Decimal
   diagnostics do not use floating point. IDs additionally require one
   row in the native response header. Two matching wrong answers do not
   yield an accepted trial.

## Files to inspect

| File | What it records |
| --- | --- |
| `plan.json` | Frozen sequence, oracle values, query hashes, binary identities, limits, isolated environment and exact commands |
| `receipts.json` | Process order, exits, shutdown dispositions, store inventories and final stability checks |
| `ids.jsonl`, `http.jsonl` | Readiness at slot zero and every attempted exchange. Request commitment, base64 wire response including error bytes, stderr offsets, monotonic bounds and original typed verdict |
| `*.err`, `*.out` | Process stderr and stdout. IDs protocol bytes are in the event stream, with any unassigned stdout tail retained separately |
| `positions.tsv` | All 318 scheduled positions, status, expected and observed integers, reason, strategies, BGP rows and per-exchange receipt |
| `paired.tsv` | Cross-API agreement, including different typed answers, identical wrong answers and cases without two typed results |
| `summary.json` | Session health, mechanism coverage, refusals, typed grades and separate missing-predicate counts |
| `EVIDENCE.sha256` | Exact outer inventory, with its own digest supplied externally |

Each exchange receipt hashes the canonical JSON line followed by its
stderr slice. `attempted` records entry into the write operation and
`sent` requires a successful write and flush or socket send. A failed write
can have transmitted a prefix. A strategy count is the number of observed
`plan_trace` BGP lines in the corresponding interval. `bgp_out_sum` may
combine nested evaluations. It is neither a distinct result count nor a
physical I/O count. A missing trace supplies no evidence of a chosen plan.
The capture clock includes client work and validation. It is unsuitable
for comparing execution performance.

The evidence contains private local paths, the ephemeral port and raw
worker messages. Keep it private. Only the separately reviewed aggregate
metadata is intended for wider distribution.
