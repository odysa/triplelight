# Routing compressed reachability probes

Private registration `union-return-358-v1`. The main study retains all ten locked graphs and case bundles from 354. A second registration isolates four patterns of outgoing-arm membership. Each registration has its own plans, digests, denominator and reports. Keep both separate from prior runs. This kit contains no engine measurements.

## Questions and treatments

Can existing lower bounds on predicate subjects avoid enough adjacency probes to pay for routing? Does explicitly surveying a stale cursor improve the trade-off?

| Arm | Executable | TL_PATH_UNION | Change under study |
| --- | --- | --- | --- |
| S | Stock | absent | Stock path |
| U | Patch | absent | Same executable as the experimental arms, default selector |
| I | Patch | bits | Raw IDs, membership state and fresh-rank hierarchy |
| T | Patch | span | Direct compressed ID access and hierarchy reuse for ordered output |
| R | Patch | route | Reuse existing subject gaps to direct eligible adjacency probes |
| V | Patch | survey | Also advance stale subject cursors at candidate time |

The primary latency contrast is **T over R**, on the full 11 timed cases of each ordinary graph separately. Keep embedded and HTTP, first and repeat separate. Use the native clock, paired block totals and geometric mean. Values above one favor R. Report wall time and all 15 pair contrasts. R over V compares the survey against passive routing. I over T repeats the raw versus compressed comparison. S over U checks the executable change. Retain the worst case and every slowdown. No default policy change follows from this registration.

The primary mechanism comparison is **V minus R** in observed probe attempts, with every signed component. Extra survey probes can displace later endpoint probes. Directed calls may save no probes when the first arm would already have stopped. No conversion of attempts to disk I/O or latency is assumed. Secondary timing strata use graph facts established before acquisition. Each ordinary graph has nine nonempty binary cases, one binary case with zero candidates and one eight-arm case. An empty answer can still have candidates. Diagnostic traces come from separate workers.

## Fixed assignment

[profiles.tsv](profiles.tsv) records the original graph and case digests and the new assignment. Graph generation in `suite.py` is unchanged. The first two profiles are timed after preflight. All remaining main profiles are diagnostic only.

| Profiles | Cases each | Diagnostic calls each | Measured calls each | Worker launches each |
| --- | ---: | ---: | ---: | ---: |
| small, expanded | 27 | 324 | 3,168 | 156 |
| control32, pressure32, control40, pressure40 | 18 | 216 | 0 | 12 |
| boundary64, boundary2, boundary1, guard1 | 19 | 228 | 0 | 12 |
| **Main total** | | **2,424** | **6,336** | **408** |
| Separate adversary | 8 | 96 | 2,304 | 156 |

The main assignment has **8,760 calls**. [adversary.tsv](adversary.tsv) assigns **2,400** more in a separate work directory. Each arm and API gets one fresh worker per block. Block zero enables `TL_PATH_UNION_TRACE=1`, takes all case names in sorted order and runs HTTP first in reverse of `SUITRV`, then embedded IDs in that order.

The 12 timed blocks take indexes 0,1,5,2,4,3 into `SUITRV`, translate by shifts 0 through 5 modulo six and pair each row with its mirror. There are six distinct rows, each occurring twice with different query-order blocks. HTTP reverses each embedded arm order. API precedence alternates by block. Within each API every arm occupies each position twice and every ordered pair of distinct arms is adjacent twice within rows. This does not balance transitions across rows.

The first row of each pair sorts timed case names by SHA-256 of `union-return-342-v1:<zero-based pair>:<name>`. The next row reverses this order. The worker runs one full pass and one repeat in the same order. Each ordinary profile has 11 timed queries, the adversary has eight. Trace flags are absent throughout timing. These process-local passes have no file-cache eviction. Either can see warm source pages.

## Graphs and independent checks

The 835- and 6,547-triple ordinary profiles include cycles, one-way tails, overlap, skew, blanks, dense regions and acyclic chains. Controls include repeated and absent predicates, constants, inverse alternatives, a sequence, nine labels, filters, repeated prebindings, slices and identity. Expected positive returns come from outgoing-neighbor traversal per start. Tests cross-check this against positive Floyd–Warshall on all directed three-node graphs including loops. Compare complete unary typed bags with multiplicity and a blank-node bijection. Some cases also assert compatible stock order beyond the unordered SPARQL guarantee.

The 32,768- and 40,960-candidate profiles use independent three-edge chains, with self-loop variants. Matched 64 and 1 MiB pairs alter only the budget. The boundary profiles hold the selected triple count and the final-rank self-loop fixed while moving between 65,535 and 65,536 candidates at depth 2 or 256. The same graph runs at 64, 2 and 1 MiB. The 1 MiB guard uses depth 8,194. `check_inputs.py` verifies count, depth and sole return via sorted topological order. Any non-loop edge strictly increases lexical rank.

The separate registration uses scale 0 only as a selector for the fixed [adversary generator](adversary.py). For each word, pair vertex i with i XOR 1 over ranks 0 through 257. Both directions exist. Each query uses a positive two-predicate alternative with the same variable at both endpoints, then explicit `ORDER BY ?x`. Reversing predicate order makes a companion case.

| Word | Outgoing labels by increasing vertex name |
| --- | --- |
| alt | p, q alternating |
| overlap | Both p and q on every edge |
| pure | p on every candidate, one additional noncandidate q edge to resolve q |
| period3 | p, q, q repeated |

The four disjoint components have 1,291 triples including the extra edge. Every case has exactly 258 distinct sorted URI answers. An independent read of serialized triples checks each labeled arc and excludes extras. The survey must recover all 258 singleton subjects outside overlap and zero inside overlap. A passive analysis can be uncertain. Ordered names define the intended sign words. Internal dictionary placement and retained decisions require independent evidence before attributing a specific encoding. A fresh optional export emits `graph.nt`, `cases.json` and eight standalone SPARQL 1.1 query files suitable for a separate Jena run.

```sh
"$PY" -IBS -Werror adversary.py --out "$FRESH_REFERENCE_INPUTS"
```

## Execution instructions

Use one reserved 64-bit Linux or macOS machine, one client and a single boot. Exclude overlapping measurements, rebuilds and other readers. Keep paths, complete receipts and inputs private. Set `PY` to CPython 3.12 or 3.14. `STOCK` and `PATCH` are absolute directories with server-enabled `triplelight` and standalone `wdbench-ids` from `bench/vldb/wdbench` built under matched settings. The stock base is `c70db09a0247c7dffbc7c144d10b157cda04bc6e`. `PATCH_SOURCE` points to the candidate checkout and `DIFF` to its cumulative patch from stock including added files. Retain the complete source, toolchain, configuration, build logs, lockfiles and QA history. Hashing a binary alone cannot establish its source.

Start from the trusted kit directory and independently retained `KIT_SHA`. The input checker regenerates even the large boundary graphs in memory. It runs before the measurement window. The offline tests only use symbolic workers and synthetic observations.

```sh
set -eu
umask 077
KIT="$PWD"
test "$(shasum -a 256 SHA256SUMS | cut -d' ' -f1)" = "$KIT_SHA"
shasum -a 256 -c SHA256SUMS
test "$(shasum -a 256 "$DIFF" | cut -d' ' -f1)" = "$(cut -d' ' -f1 PATCH.sha256)"
(cd "$PATCH_SOURCE" && shasum -a 256 -c "$KIT/SOURCE.sha256")
"$PY" -IBS -Werror tests.py -v
"$PY" -IBS -Werror check_inputs.py
```

For a subsequent compatible source revision, bind a **fresh** copy before freezing either registration. The command hashes changed files, verifies the supplied source manifest and prints the new kit seal. `PATCH.sha256` uses the fixed logical name `treatment.diff`. Use a new directory outside the existing kit. Switch to the new copy and repeat all checks with its independently retained digest. Review the protocol if a revision changes semantics, flags or counters.

```sh
"$PY" -IBS -Werror matrix.py bind --source-root "$PATCH_SOURCE" --patch "$DIFF" \
  --source-manifest "$REVISED_SOURCE_MANIFEST" --out "$NEW_KIT"
```

Choose two empty or absent absolute work directories outside the kit. Freeze both registrations before acquisition and retain the two printed digests externally. One registration includes the complete ten-profile schedule and the other contains only the adversary.

```sh
SEAL=$("$PY" -IBS -Werror matrix.py freeze --work "$WORK" --stock-bin "$STOCK" --patch-bin "$PATCH")
SIGN_SEAL=$("$PY" -IBS -Werror matrix.py freeze --adversary --work "$SIGN_WORK" --stock-bin "$STOCK" --patch-bin "$PATCH")
printf 'main %s\nadversary %s\n' "$SEAL" "$SIGN_SEAL"
```

Run serially. Inspect every exit code. The following helper records nonzero statuses without discarding failed runs. A controller interruption needs manual confirmation that all workers have stopped before proceeding. In that circumstance use `matrix.py report` with the same flags plus `--interrupted` for the first audit if no report has started.

```sh
collect_union_registration() {
  run_rc=0
  report_rc=0
  "$PY" -IBS -Werror matrix.py run "$@" || run_rc=$?
  "$PY" -IBS -Werror matrix.py report "$@" || report_rc=$?
  printf 'acquisition %s, replay %s\n' "$run_rc" "$report_rc"
}
collect_union_registration --work "$WORK" --seal "$SEAL"
collect_union_registration --adversary --work "$SIGN_WORK" --seal "$SIGN_SEAL"
```

Keep every original `registration.json`, `<profile>/pin`, `plan/`, `run/`, log, status and report. The controller creates each step once and continues through profile-level failures. A profile without a start receipt may have no report. Keep its full assignment and error. Check `uniform_recorded_host` for each registration, save acquisition conditions separately and verify same-boot custody independently on platforms lacking a boot identifier. Never substitute observations. A read-only single-profile audit writes JSON to stdout.

```sh
d="$WORK/guard1"
"$PY" -IBS -Werror report.py --plan "$d/plan" --pin "$(cat "$d/pin")" --output "$d/run"
```

## Counter and failure contract

The four enabled modes emit the exact `DIAGONAL342` prefix with mode, status, arms, candidates, scc_bytes, count_seeks, fill_seeks, edge_seeks, order_seeks and rows. Mode-specific suffixes are ordered.

| Mode | Suffix |
| --- | --- |
| I | `id_capacity fresh_bytes stack_bytes domain_complete` |
| T | `id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes domain_complete` |
| R, V | T suffix followed by `survey_seeks singleton directed` |

A two-arm domain hit proves at least one outgoing label. An exhausted or strictly greater subject endpoint excludes that arm. A cursor trailing the hit is inconclusive. R reuses only existing evidence. V advances any stale subject cursor at the hit. At most one extra seek is needed. A forced advance can displace at most one later regular subject probe because the next target strictly increases. Accepted T and R must agree on fill probes. The difference T fill minus V fill lies between zero and V's survey count. Materialization order probes are checked separately.

The 40-byte LP64 block entry uses seven bits for width. R and V use the remaining 57 bits of that word to summarize up to 129 subject decisions. `singleton` counts proofs before compression. `directed` counts adjacency calls using a retained proof. A rank may have several calls. Each admitted rank makes at least one. Residue selection retains at least one quarter of known positions, rounded up, and blocks of up to 35 positions are exact. A fully classified block retains at least its length capped at 56. These are lower bounds on usable directions. Each directed call saves zero or one arm probe. I and T have equal edge attempts. The edge reduction from T to either routed arm cannot exceed the latter's directed count. All routing counters must be zero outside binary unions. `tests.py` checks the stale-cursor model on 4,096 subject and object patterns.

In `probe_deltas`, compared minus baseline is signed for every component and the total. The total sums count, fill, survey, edge and order probes. It excludes singleton and directed counters. Only pairs with accepted stages have deltas. A subsequent API failure can still leave these counters useful. Consult `diagnostic` for every available marker and the corresponding answer verdict.

Payload accounting separates raw capacity in I from retained compressed bytes in T, R and V. I can fall back to an exact refill. The compressed layouts never refill. The charged search payload is 4n plus hierarchy and peak stack reservations after mark admission. The hierarchy rounds n up to 64-bit words repeatedly until one word remains. Moving stacks from a to b pairs costs up to max(16a + 12b, 4a + 16b). The compressed component peak is max(construction peak, retained IDs + search, retained IDs + hierarchy + output). Add raw ID bytes separately for I's search. Incomplete candidate counts are lower bounds. These figures exclude other operator and allocator costs. They differ from the configured query allowance, cache and process RSS.

Only pressure-labelled cases may decline or return an engine memory limit without invalidating preflight. Memory limits still count as failed answers. Preserve a correct fallback separately from an accepted search. An unexpected diagnostic failure or disagreement blocks timing for that profile. An aborted exchange ends its worker and leaves remaining requests blocked. Check `coverage`, `failures`, `diagnostic_admission`, `comparison_errors` and `unsafe` alongside `valid`. No complete-case filtering earns speed credit.

## Measurement boundaries

The stock CLI builds an external four-order snapshot with a single loader, then verifies it in a separate process. Both APIs check the exact triple count. Stored files and executable hashes are rechecked. Each profile uses 32 MiB cache, one Rayon thread, the HTTP server's default workers and no statistics. Engine timeout is 10 seconds with three seconds of exchange grace. Startup has 30 seconds. Build and verification each have 180 seconds. Answer caps are 100,000 rows and 33,554,432 bytes.

Embedded `ids_ns` covers ID execution and consumption before typed answer export. `http_ns` covers a fresh POST through full drain. Observer wall time covers the exchange and includes export. Admission, readiness, verification, hashing and archival sit outside query clocks. Complete successful bodies are keyed by SHA-256 under `run/bodies/`, complete HTTP failures under `run/errors/`. Truncated transports, over-limit bodies and status-only embedded errors can have no complete body. Preserve their records and logs.

Only fully verified and correct profiles with measured blocks receive estimates. Per API, pass and clock, compute nearest-rank percentiles and serial QPS from summed service times. Divide first-listed by second-listed arm totals within each block. Report all 12 ratios, geometric mean, worst per-case native regression, individual query distributions and worker peak RSS. Per-case p95 and p99 both equal the maximum with 12 blocks. Preserve raw timing blocks and every adverse sign. These are targeted synthetic comparisons within the registered workloads.
