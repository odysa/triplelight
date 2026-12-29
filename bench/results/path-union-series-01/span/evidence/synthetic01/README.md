# Union diagonals with direct compressed rank access

Private registration kit `union-return-354-v1`. This extends the ten fixtures in the locked 348 experiment. The graphs, case bundles, query-selection rules, service clocks and budgets are unchanged. The new registration has nine arms, a balanced 18-block timing design, separate admission checks and complete bounded HTTP failure bodies. Keep previous registrations intact. The packet contains no engine measurements.

## Questions and controls

The primary comparison is I over T for each ordinary graph, API and worker pass. It asks whether direct access to compressed candidate IDs and reuse of the fresh-rank hierarchy improve service time. T changes collection, rank access and survivor enumeration together. Report L over I to expose the cost and benefit of pruning visited ranks. Compare I and T coverage on each memory profile against L and A. Preserve successful fallbacks separately from accepted specializations. Use S over U to check the effect of changing the executable. Report S over T, U over T and every remaining contrast, all cases and both clocks, including regressions. The registration carries no default-enablement threshold.

| Arm | Binary | `TL_PATH_UNION` | Mechanism |
| --- | --- | --- | --- |
| S | stock | absent | Stock path |
| U | patch | absent | Patched default, sham |
| P | patch | packed | Two scans, u32 ranks with successor links |
| C | patch | compact | Two scans, one state word without successor skips |
| B | patch | single | One scan, P's wide search |
| A | patch | adaptive | One scan, u16 or u32 ranks, joint stack growth |
| L | patch | plain | Raw IDs, one u32 state, frames moved before active ranks |
| I | patch | bits | L plus a hierarchy over fresh ranks |
| T | patch | span | Indexed membership over compressed IDs, hierarchy reused for ordered output |

## Before running

Use a dedicated 64-bit Linux or macOS host and CPython 3.12 or 3.14. Keep both binaries on the same boot throughout a run. Use one client, no overlapping experiments and absolute private directories. Each of `STOCK` and `PATCH` contains the server-enabled `triplelight` and standalone `wdbench-ids` from `bench/vldb/wdbench`, built with matched flags. The stock base is `c70db09a0247c7dffbc7c144d10b157cda04bc6e`. `PATCH_SOURCE` points to the cumulative patched checkout. `DIFF` is its cumulative text diff from stock. The binding in `PATCH.sha256` uses the label `treatment.diff` independently of the actual filename. Keep build logs, toolchain, feature flags, lockfiles and source provenance. A binary hash alone cannot establish which code was built.

Start from the kit directory with an empty or absent `WORK` under a trusted parent. Compare the kit's manifest hash to the separately held seal before use.

```sh
set -eu
umask 077
KIT="$PWD"
PY=python3.12
shasum -a 256 SHA256SUMS
shasum -a 256 -c SHA256SUMS
test "$(shasum -a 256 "$DIFF" | cut -d' ' -f1)" = "$(cut -d' ' -f1 PATCH.sha256)"
(cd "$PATCH_SOURCE" && shasum -a 256 -c "$KIT/SOURCE.sha256")
"$PY" -IBS -Werror tests.py -v
"$PY" -IBS -Werror check_inputs.py
```

For a later source revision only, first create a fresh bound kit with the following command. It needs the cumulative text patch including added files. It rehashes the changed paths and verifies the supplied source manifest when present. Use a new destination outside the current kit. Switch to the new kit, record its printed seal separately and run the preceding checks there. The older kit and data remain unchanged.

```sh
"$PY" -IBS -Werror matrix.py bind --source-root "$PATCH_SOURCE" --patch "$DIFF" \
    --source-manifest "$REVISED_SOURCE_MANIFEST" --out "$NEW_KIT"
```

## Freeze, acquire, audit

Freeze all ten plans before acquisition. The command checks profile order, graph and case digests, schedules, executable identities, matrix denominator and kit identity. Record the printed registration digest outside `WORK` together with the kit seal, environment and acquisition conditions. Keep paths private.

```sh
SEAL=$("$PY" -IBS -Werror matrix.py freeze --work "$WORK" --stock-bin "$STOCK" --patch-bin "$PATCH")
printf '%s\n' "$SEAL"
```

Acquire once, then replay even on a nonzero acquisition status. Each profile has a fresh snapshot, 18 diagnostic workers and its own pin. The controller continues through individual profile failures. It records nonzero exits and refuses to overwrite prior results or rerun a step. Setup failures, interruptions, partial receipts and blocked slots stay in the original directory.

```sh
run_rc=0
report_rc=0
"$PY" -IBS -Werror matrix.py run --work "$WORK" --seal "$SEAL" || run_rc=$?
"$PY" -IBS -Werror matrix.py report --work "$WORK" --seal "$SEAL" || report_rc=$?
printf 'acquisition %s, replay %s\n' "$run_rc" "$report_rc"
cat "$WORK/report.json"
```

If the entire acquisition controller was interrupted, wait for all its workers to exit before a first `matrix.py report` with `--interrupted`. A profile without even a start receipt may have no summary. Keep its assigned denominator and replay error. To inspect a single completed or interrupted profile again, use the read-only auditor below, directing output to a fresh location if saving it.

```sh
d="$WORK/guard1"
"$PY" -IBS -Werror report.py --plan "$d/plan" --pin "$(cat "$d/pin")" --output "$d/run"
```

`WORK/registration.json` binds every plan pin. Each `WORK/<profile>/` contains `pin`, `plan/`, `run/`, step logs, statuses and `report.json`. Preserve complete raw directories. Recheck the separately held seal on any transferred archive. `uniform_recorded_host` compares recorded characteristics across profiles. Linux records a boot digest when available. Without a boot ID the operator must separately document same-boot custody. No cross-build timing should be inferred from different studies.

## Assignment

[profiles.tsv](profiles.tsv) gives exact input digests and counts. The order is small, expanded, control32, pressure32, control40, pressure40, boundary64, boundary2, boundary1 and guard1. Each arm and API gets a fresh worker process in every block. Diagnostic block zero runs HTTP first in reverse of `SPUBCALIT`, then embedded in that order. It covers every case once in sorted order and enables `TL_PATH_UNION_TRACE=1`. The eight pressure, boundary and guard profiles are diagnostic only.

| Profiles | Cases each | Diagnostics each | Timed calls each | Workers each |
| --- | ---: | ---: | ---: | ---: |
| small, expanded | 27 | 486 | 7,128 | 342 |
| control32, pressure32, control40, pressure40 | 18 | 324 | 0 | 18 |
| boundary64, boundary2, boundary1, guard1 | 19 | 342 | 0 | 18 |
| **Total** | | **3,636** | **14,256** | **828** |

The full matrix assigns **17,892 calls**. For each ordinary graph, 11 cases receive 18 matched blocks after preflight. The timed order takes indexes 0,1,8,2,7,3,6,4,5 into `SUPCBALIT`, translates those indexes modulo nine and places each row next to its reverse. HTTP reverses the embedded row. The leading API alternates by block. Every arm occupies every ordinal twice per API. Every ordered pair of distinct arms occurs twice as adjacent workers within rows. The diagnostic order is fixed and excluded from timing.

For each pair of blocks the old SHA-256 query-order seed `union-return-342-v1` and the zero-based pair index generate a common permutation. The second block reverses that permutation. Each worker traverses it twice, as first and repeat. These are process-local passes with no file-cache eviction. New workers may see warm pages. Neither pass establishes a cold filesystem.

## Truth, pressure and failures

The small and expanded graphs have 835 and 6,547 triples. They include mixed-label cycles, sinks, duplicate and missing predicates, blanks, dense components, skew, acyclic chains and an eight-arm return. Other cases check identity, inverse alternatives, sequences, a ninth label, constants, prebound repeats, slices and filters. Per-start positive reachability seeds outgoing neighbors, excluding a zero-length identity. It is compared with positive Floyd–Warshall on every three-vertex digraph. Unary typed answers check multiplicity and blank-node bijection. For ordered cases, first outgoing arm and subject order include edges to ineligible sinks. This adds a stock order compatibility check beyond the unordered SPARQL guarantee.

The 32,768 and 40,960 pressure families use separate chains of three edges. A self-loop variant adds one candidate and one answer on the first or last arm. Matched 64 and 1 MiB profiles change only the memory budget. The boundary graph crosses 65,535 and 65,536 candidates at depths 2 and 256. The four arms and first-step cardinality stay fixed, as does the only answer at the last rank. The same graph runs at 64, 2 and 1 MiB.

The 1 MiB guard replaces depth 256 with 8,194. Exact narrow A needs at least 1,048,570 bytes to grow past 8,192 unresolved ranks, leaving only six bytes before input and cursors. Wide A already exceeds the limit at 65,536. For I at 65,536 with exact IDs, marks and hierarchy, moving the frames first can admit depth 8,194 with 24,416 bytes left for other charges at the smallest sufficient move. Actual geometric targets, retained slack, input and storage cursors determine admission. T also changes collection and output lifetime. These are hypotheses. A valid decline or a successful fallback must remain visible. Every non-loop edge in the pressure fixtures strictly increases lexical rank. `check_inputs.py` independently verifies topological depth, equal selected counts and last self-loop. Avoid all-pairs closure on the deep guard.

Only pressure-labelled cases may decline or return a memory-limit error without invalidating the protocol. A memory limit still counts as a failed answer. An unexpected diagnostic failure or disagreement between accepted markers blocks the timing phase for the profile. A broken exchange terminates that worker, leaving its remaining calls blocked. Every assigned call stays in coverage as correct, failed, unverified or blocked. Inspect `diagnostic_admission`, `diagnostic`, `failures`, `unsafe` and `comparison_errors` alongside `valid`. The admission table separates declined optimizations with correct fallback from terminal memory failures. `unavailable` means no verified marker, including expected off modes.

## Trace contract

All seven enabled modes require the original `DIAGONAL342` prefix with mode, status, arms, candidates, scc_bytes, count_seeks, fill_seeks, edge_seeks, order_seeks and rows. The per-mode suffixes are exact and ordered.

| Modes | Suffix |
| --- | --- |
| P, C | empty |
| B, A | `id_capacity rank_bytes stack_capacity domain_complete` |
| L, I | `id_capacity fresh_bytes stack_bytes domain_complete` |
| T | `id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes domain_complete` |

P and C report requested SCC payloads 28n and 20n. B and A report actual reservation peaks R(3n + 4K), with rank width R and peak overlapping stack pairs K. All raw layouts add eight bytes per retained ID slot. B and A perform one intersection. L and I can switch to a census plus exact refill when a geometric replacement cannot fit. A successful counted refill must report matching count and fill probes. T never refills. Accepted domain, cardinality, output and order-probe counters must agree within API and case. Compare adjacency seeks separately within C/L and P/B/A/I/T.

For L, I and T the charged SCC peak is 4n + H + V after successful mark admission. H is zero for L. Otherwise count words by repeatedly rounding n up to words of 64 bits until one remains, and multiply the sum by eight. V is the peak stack reservation in bytes. A move from a to b pairs charges max(16a + 12b, 4a + 16b). V may differ from depth and need only be divisible by four.

T groups at most 129 IDs per block, counting the base. A power-of-two directory uses 40 bytes per slot on LP64. Bounds include packed residual words, old and new directory overlap, and suffix staging. With retained bytes I, construction peak P, search Q and output W, the component peak must equal max(P, I + Q, I + H + W). The reused hierarchy survives into output. Raw search footprints exclude output and cursor charges, so compare them to T's search footprint on equal terms. Component peaks, whole-process RSS and configured limits measure different quantities.

An incomplete domain is a lower bound and can appear only on a decline without workspace, edge or output work. Prior successful charges remain observable on later failure. A declined optimization never commits output. It can still have made an output reservation before discarding its private stage.

## Clocks and artifacts

The stock CLI builds a bare external four-order snapshot with a single loader and verifies it in a separate process. Both APIs use that snapshot and exact triple-count readiness. Stored files and executable hashes are rechecked after acquisition. Engine timeout is 10 seconds with a three-second exchange grace period. Startup has 30 seconds. Build and verify each have 180 seconds. The cache target is 32 MiB, Rayon one thread, the HTTP server its default workers and no statistics. Caps are 100,000 rows and 33,554,432 bytes.

Embedded `ids_ns` covers ID execution and consumption before answer export. `http_ns` covers a fresh POST through full body drain. Observer wall time includes exchange and answer export. Startup, answer verification, hashing and archiving sit outside those clocks. Complete successful bodies are keyed by SHA-256 in `run/bodies/`. The worker helper also retains complete HTTP failures under `run/errors/`, with `record.failure_body` binding their bytes. Truncated transports, over-limit bodies and status-only embedded errors can have no complete body. Preserve their errors, worker logs and missing slots. The framing helpers and upstream license remain under `support/`.

Only valid and completely correct ordinary panels receive speed estimates. Per API, pass and clock, quantiles use nearest rank. Serial QPS divides successful calls by summed service seconds. For all 36 contrasts, divide the first arm's total nanoseconds in each block by the second's and take the geometric mean of those ratios. Above one favors the second arm. Keep block totals, individual ratios, per-case estimates, worst native regressions and RSS. This is a synthetic mechanism test with descriptive comparisons and no inference to deployment or larger datasets.
