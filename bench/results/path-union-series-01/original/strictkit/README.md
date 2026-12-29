
# Positive return across predicate alternatives

This kit registers a local mechanism test on a synthetic RDF graph. It has no measured result. Its questions are whether a union of labels identifies all positive return paths, whether the original output order survives pruning, and which graph shapes benefit from the two SCC layouts. A separate pressure profile tests whether a narrower representation can make a complete answer possible at the same budget.

## Strict RDF fixture

The original short URN prefix elicited a Jena RIOT warning on the first triple. This registration uses the reserved example domain `https://example.org/union/` with the same suffixes. Retain the original registration as diagnostic evidence. The schedule generator and seed, source functions, statement order, blank labels and limits are fixed across registrations. Audit generated input bytes and case files under the bijection. Treat all elapsed measurements separately, because IRI lengths change.

## Prepare and run

Use Linux or macOS with CPython 3.12 or 3.14. Use an otherwise idle machine, a new private work directory on local disk and trusted executables. Use stock at `c70db09a0247c7dffbc7c144d10b157cda04bc6e` and the matched revision with the union patch. `SOURCE.sha256` identifies the inspected patched interfaces. Keep both checkout identities, patch, compiler, features, lockfiles and build logs with the experiment. A binary digest alone cannot prove its provenance.

Each of `STOCK` and `PATCH` must contain both `triplelight` built with the server feature and `wdbench-ids` from `bench/vldb/wdbench/Cargo.toml`, using identical release settings. Use the existing WDBench build recipe. `support/` holds the upstream worker and framing helpers plus their license. No package installation is needed.

From the kit, with `PATCH_SOURCE` pointing to the patched checkout, verify the kit and run the offline tests.

```sh
KIT="$PWD"
shasum -a 256 -c SHA256SUMS
(cd "$PATCH_SOURCE" && shasum -a 256 -c "$KIT/SOURCE.sha256")
python3.12 -IBS -Werror tests.py -v
```

Use a fresh directory for every registration. Precommit the printed pin and the execution environment separately before collecting. `WORK` below is an existing empty directory with a trusted parent. A normal run uses no external services. Only HTTP loopback and private files are used. The script runs no builds of executables.

```sh
python3.12 -IBS -Werror runner.py freeze \
  --stock-bin "$STOCK" --patch-bin "$PATCH" --out "$WORK/plan" > "$WORK/pin"
cat "$WORK/pin"
```

Execute the fixed assignment once and audit even after an unsuccessful run. Preserve the entire output and the command exit statuses. Never overwrite a failed attempt or choose a different schedule after looking at its times.

```sh
PIN=$(cat "$WORK/pin")
python3.12 -IBS -Werror runner.py run \
  --plan "$WORK/plan" --pin "$PIN" --output "$WORK/run"
python3.12 -IBS -Werror report.py \
  --plan "$WORK/plan" --pin "$PIN" --output "$WORK/run" > "$WORK/report.json"
```

To run just untimed diagnostics use `--cycles 0` at freeze. The default `--cycles 1` requests four complete blocks after diagnostics. Up to four cycles are supported. `--scale 1` through `--scale 16` repeats disconnected copies of the shape families, leaving the tiny regression examples fixed. Keep each scale in a distinct registration. `--timeout 10 --memory-mib 64 --cache-mib 32 --threads 1` are the defaults. The thread knob sets Rayon. The HTTP server still uses its normal CPU-dependent worker count. There is one client and no parallel request stream.

## Independent answer contract

`suite.py` creates one sorted set of N-Triples and unary SELECTs. For every start vertex, visited-set search begins at its outgoing neighbors. A nonempty walk back to the start qualifies exactly once. No SCC, candidate pruning or executor is used to compute this answer. Separate computations evaluate fixed endpoints, reversed edges, sequences, repeated VALUES, filtered rows, and a join with repeated blank-node bindings. For star on a repeated column, every subject and object qualifies by zero steps. Predicate-only terms do not qualify. The model tests cover all 512 directed graphs on three labelled vertices against Boolean transitive closure, including self-edges.

For this builder and this alphabet, directed start order is first occurrence by written arm and then ascending sorted subject ID. A returner with an edge to a sink in its first arm must retain that place even if its cycle is on a later arm. A pair of swapped arms, their two slices, an outer inverse and an explicit ORDER BY test this separately. Unordered SPARQL permits alternative orders. Order here is a stronger compatibility requirement, including the particular slice expected from stock. An order failure invalidates the experiment and is recorded separately from a full-bag mismatch.

The checker decodes each complete SRJ body, rejects duplicate keys, requires exactly the projected column bound on every row and compares multiplicities. It checks the separate Rust ID row count too. In a unary projection, a bijection of blank names exists exactly when the multisets of their multiplicities agree, after checking all named bindings. Ordered checks use first-occurrence renaming. A diagnostic blank join exercises unequal multiplicity. This rule only applies to these unary, fully bound result tables.

The default graph has 835 triples. Its SHA-256 is `0ee9eb027d53646702a24a7c0952e5509248c98b201856ad80366fb76e6c3686`. The encoded case bundle hashes to `7e22c5a9c9baeee1605b19c906fa19893ab9482f14f8ae39a28074396d5fcbe3`. The fixed timed core covers eleven active cases. The table reports model cardinalities for scale one.

| Cases | Distinct resolved arms | Candidates | Positive rows |
|---|---:|---:|---:|
| base, swapped, duplicate | 2 | 5 | 5 |
| blank_mixed | 2 | 5 | 5 |
| no_candidates | 2 | 0 | 0 |
| mixed, mixed_reverse | 2 | 192 | 192 |
| skew | 2 | 13 | 13 |
| acyclic | 2 | 30 | 0 |
| dense | 2 | 20 | 20 |
| eight | 8 | 8 | 8 |

The remaining sixteen queries are diagnostic controls. Examples include a ninth distinct label, eight effective labels plus duplicates and an absent label, inverse and sequence arms, selective filtering, constant endpoint, single-link closure, prebound bags, identity and slices. The mixed family has cross-label cycles, overlapping edges, self-loops and one-way spurs. The dense component stresses repeated successor probes. The skewed hub has only twelve reciprocal neighbors among 96 leaves. The DAG keeps thirty candidate vertices yet has no positive answers.

## Design and gate

`S` is genuine stock, `U` is the patched executable with the switch absent, `P` is that same executable with `TL_PATH_UNION=packed` and `C` uses `compact`. The sham separates patch and code layout effects from enablement. The plan pins all four executable files and requires different stock and patched digests for each API. Child environments are explicit. Ambient TripleLight controls are excluded.

The stock CLI imports the synthetic graph once with external sorting, four physical orders and serial loading. The stock verifier runs separately. Both APIs open exactly this bare snapshot. Files and binary identities are checked before and after, with a fresh scratch directory per session. Readiness verifies the exact triple count, via the pipe greeting or HTTP COUNT. The latter warms some state. The snapshot digest scan and diagnostics also warm files. Treat first as the first traversal in a fresh worker, repeat as a second traversal within that worker. Neither is a cache-eviction experiment.

Block zero has eight separate diagnostic processes covering all 27 cases on each API and arm. Only these processes set `TL_PATH_UNION_TRACE=1`. Every P and C active call requires exactly one matching accepted marker with independently checked candidate, arm, scratch and unsliced row counts. Unsupported controls require no marker. Planner-dependent controls use the registered `observe` policy. Raw stderr offsets delimit markers. A stray marker on stock, sham or a measured worker invalidates the session. Activation is established in separate diagnostics. Timed calls contain no trace instrumentation.

Unexpected diagnostic failures block all 704 timed assignments. All diagnostics are attempted unless infrastructure fails. The normal complete schedule is 40 workers and 920 checked answers. For each four-block cycle the Rust ID orders are `SUCP UPSC PCUS CSPU`. HTTP reverses each order. The first API alternates by block. Each arm occupies every position and each directed adjacent arm pair occurs exactly once per API per cycle. All arms share the same deterministic query permutation per block. The next block reverses that permutation. Each worker runs first and repeat in the same query order. A failed exchange is never retried. A transport abort closes the worker and leaves its remaining requests explicitly blocked.

## Pressure is a separate experiment

Register the following knobs in a new directory and use the same run and replay commands.

```sh
python3.12 -IBS -Werror runner.py freeze \
  --stock-bin "$STOCK" --patch-bin "$PATCH" --out "$WORK/pressure-plan" \
  --pressure 32768 --memory-mib 1 --cycles 0
```

Any even pressure size from 128 to 65,536 is allowed at scale one. Each disconnected three-edge chain contributes two candidate midpoints and no cycle. An additional self-loop makes the positive controls return precisely one row in either arm order. At 32,768 candidates the packed arrays including IDs require 1,179,648 bytes and compact needs 917,504 bytes, before other charges. Adding the ring raises these by 36 and 28 bytes. The packed arrays alone exceed 1 MiB. Compact admission still depends on other live allocations. Use a separate high-budget control with the same graph to check the complete baseline. Further bracketing can use 24,576 and 40,960 candidates. Do not pool profiles.

Only pressure-labelled cases permit explicit declines and `memory_limit` as valid experimental outcomes. A refusal is still a failed answer. No pressure profile earns timing ratios. A successful fallback and an accepted optimized answer are distinguished by the diagnostic event. Arrays exceeding the registered budget fail the gate. API status, event, rows and independently verified body all matter. An empty answer alone cannot prove that a path was evaluated.

## Evidence and interpretation

Every result retains the native status, response commitment, actual typed body on success, trace range, independent verdict and elapsed clocks. Non-success responses use the helper's status classification and preserve the HTTP code when available. Worker logs retain PID, launch controls, setup, CPU usage and process peak RSS from wait4 when available. RSS includes startup, cache, allocator and worker threads. It is separate from scratch-array payloads and from the per-query engine budget. A watchdog adds three seconds to the engine timeout. Startup has thirty seconds, build and verify each have 180. The 100,000-row and 33,554,432-byte caps are held fixed.

`report.py` regenerates the graph, cases and assignment, verifies receipts, logs and bodies and reports coverage, per-case failures, unverified prefixes and blocked slots. A complete pressure experiment can be `valid` with failed answers. Inspect `coverage` and `timing_evidence`. Corrupt commitments fail closed. Keep the original files if an interrupted or corrupt archive cannot be scored. Checksums detect drift, and require independent custody of the plan pin and result archive.

Only all-correct complete ordinary panels get latency summaries. Rust `ids_ns` measures ID execution and consumption before SRJ export. HTTP `http_ns` covers a fresh connection per POST and full response drain. Observer `wall` includes worker protocol and export but excludes answer validation, archiving, readiness and worker startup. API and pass are always separate. Quantiles use nearest rank. Serial QPS is the number of successful requests divided by the sum of their individual service times. It is a single-client service rate, excluding inter-request harness work. Reported ratios divide A's total nanoseconds in a block by B's matched total, then take the geometric mean across blocks. A ratio above one favors B. Preserve the sham result, each block, every query, both clocks and the worst native regression. Four blocks are descriptive. Tiny synthetic results provide neither a deployment threshold nor a workload-wide claim.
