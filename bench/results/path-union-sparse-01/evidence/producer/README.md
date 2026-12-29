# Sparse stack membership on positive union paths

Private experiment `union-return-361-v1`. The template deliberately has **unbound source pins**. It contains no native results. Use a fresh bound copy to test the final sparse build. Keep all previous registrations intact.

## Hypothesis and design

Can indexing unresolved Tarjan vertices by rank bucket avoid the per-candidate state word at 1 MiB without losing ordinary-query speed? The earlier real target motivated a synthetic count of 179,616 candidates. Its actual DFS depth, ID density, output cost and behavior at this allowance remain unknown.

| Arm | Executable | TL_PATH_UNION | Mechanism |
|---|---|---|---|
| S | Stock | absent | Unpatched control |
| U | Patch | absent | Default-path sham |
| I | Patch | bits | Raw candidate IDs and direct state |
| T | Patch | span | Compressed IDs and direct state |
| V | Patch | survey | Compressed IDs and surveyed outgoing-arm gaps |
| K | Patch | sparse | Compressed IDs and a bucketed inverse of the active stack, no routing or restart |

The primary comparison is T over K on all 11 timed cases per ordinary profile, independently by API and pass. Divide native times summed within a block, then take the geometric mean over the 12 ratios. Above one favors K. Keep the 12 individual ratios, wall clock, all 15 pair contrasts including I/T and S/U, worst cases, RSS and slowdowns. Estimates require a fully correct and verified profile. Report preflight behavior separately. A rejected optimization earns no latency comparison.

[profiles.tsv](profiles.tsv) and [suite.py](suite.py) are unchanged from 358. There are **8,760 assigned requests** in the main registration. The independent challenge adds **60 diagnostic requests** in a separate registration.

| Profiles | Cases each | Diagnostic calls each | Timed calls each |
|---|---:|---:|---:|
| small, expanded | 27 | 324 | 3,168 |
| control32, pressure32, control40, pressure40 | 18 | 216 | 0 |
| boundary64, boundary2, boundary1, guard1 | 19 | 228 | 0 |
| Separate adversary | 5 | 60 | 0 |

Each block launches six fresh workers per API, serially. Diagnostic block zero traces every sorted case, HTTP first in reverse of `SUITVK` and embedded second in that order. Timed blocks use the six translations of the index order 0,1,5,2,4,3 over that alphabet, each beside its mirror. Each position and each distinct directed adjacency occurs twice per API within rows. HTTP mirrors the embedded order and the leading API alternates. The old query seed `union-return-342-v1:<zero-based pair>:<case>` gives the SHA-256 sort order in the first block of each pair. Reverse it in the second. Each timed worker performs first and repeat passes in the same order with tracing off. Neither pass guarantees cold source pages.

## Independent pressure challenge

[adversary.py](adversary.py) builds one sorted 184,852-triple graph. Each case runs once per arm and API with 1 MiB query allowance. Selected triples match within each chain pair. Every non-loop candidate edge increases lexical rank by one. A single loop gives one answer. Sources and sinks preserve the candidate set at breaks. The generator and ordered query bundle are fixed here. The graph digest field in [adversary.tsv](adversary.tsv) says `registration` because the full graph is generated and hashed at freeze. Verify its hash against the separate input checker before acquisition.

| Case | Candidates | DFS depth | Question |
|---|---:|---:|---|
| cap65535 | 65,536 | 65,535 | Can K fit the last legal active slot? |
| cap65536 | 65,536 | 65,536 | Does redirecting one arc force refusal? |
| wide64 | 179,616 | 64 | Can many short strips fit? |
| wide40960 | 179,616 | 40,960 | Does bridging strips change admission? |
| star64 | 64 | 2 | Do returned children remain addressable on the active stack? |

The star has 63 two-way spokes, 64 positive answers and one rank bucket. K should reach 64 active slots and a 64-comparison inverse walk at depth two. Chain searches should have equal active and frame peaks, zero bucket walks and a full-stack refusal if admitted capacity is below required depth. These expectations depend on ascending rank order. Inspect any mismatch. The four chain cases allow pressure outcomes. The star requires a correct answer and expected activation.

The main pressure graphs test 32,768 and 40,960 candidates, transitions from 65,535 to 65,536 at matched cardinality, depths 2 and 256, and the 8,194 guard. The ordinary cases include mixed cycles, overlaps, skew, sinks, blanks, slices, repeated labels, inverse and prebound controls. The independent checker uses topological chain lengths and self-loops for long paths. Tiny references use per-start positive walks. Match the entire unary typed bag, blank-node bijection and required order. Preserve every failed, unverified or blocked slot.

## Bind and register

Use a single reserved LP64 Linux or macOS machine, one boot, no other timing jobs and absolute private paths. Set `PY` to CPython 3.12 or 3.14. Supply the cumulative text diff including new files against stock `c70db09a0247c7dffbc7c144d10b157cda04bc6e`, its reviewed checkout and changed-file SHA-256 manifest. Binding creates a new directory and verifies the supplied source list. Archive source, lockfiles, build flags, toolchain and QA logs separately. Keep the printed kit digest independently.

```sh
set -eu
umask 077
cd "$TEMPLATE"
test "$(shasum -a 256 SHA256SUMS | cut -d' ' -f1)" = "$TEMPLATE_SHA"
shasum -a 256 -c SHA256SUMS
KIT_SHA=$("$PY" -IBS -Werror matrix.py bind --source-root "$PATCH_SOURCE" \
  --patch "$DIFF" --source-manifest "$SOURCE_MANIFEST" --out "$KIT")
printf 'bound kit %s\n' "$KIT_SHA"
cd "$KIT"
test "$(shasum -a 256 SHA256SUMS | cut -d' ' -f1)" = "$KIT_SHA"
shasum -a 256 -c SHA256SUMS
test "$(shasum -a 256 "$DIFF" | cut -d' ' -f1)" = "$(cut -d' ' -f1 PATCH.sha256)"
(cd "$PATCH_SOURCE" && shasum -a 256 -c "$KIT/SOURCE.sha256")
"$PY" -IBS -Werror tests.py -v
"$PY" -IBS -Werror check_inputs.py
```

Tests use mock workers, a 62-triple miniature challenge and symbolic full-size counters. The separate input checker regenerates all graphs and prints the challenge graph digest on stderr. Do this before timing. `STOCK` and `PATCH` are matched binary directories containing server-enabled `triplelight` and `wdbench-ids`. Use two fresh registered work roots. Retain both registration digests externally.

```sh
SEAL=$("$PY" -IBS -Werror matrix.py freeze --work "$WORK" --stock-bin "$STOCK" --patch-bin "$PATCH")
CAP_SEAL=$("$PY" -IBS -Werror matrix.py freeze --adversary --work "$CAP_WORK" --stock-bin "$STOCK" --patch-bin "$PATCH")
printf 'main %s\nchallenge %s\n' "$SEAL" "$CAP_SEAL"
shasum -a 256 "$CAP_WORK/adversary/plan/graph.nt"
```

Acquire each exactly once. Review the return codes before starting another registration. If the controller was interrupted, first ensure all workers have exited, then add `--interrupted` to the first report invocation. Keep every step log and raw directory, even when no report can be constructed.

```sh
collect_sparse_registration() {
  run_rc=0
  report_rc=0
  "$PY" -IBS -Werror matrix.py run "$@" || run_rc=$?
  "$PY" -IBS -Werror matrix.py report "$@" || report_rc=$?
  printf 'acquisition %s, replay %s\n' "$run_rc" "$report_rc"
}
collect_sparse_registration --work "$WORK" --seal "$SEAL"
collect_sparse_registration --adversary --work "$CAP_WORK" --seal "$CAP_SEAL"
```

To audit a single profile again, direct stdout to a fresh file if saving it.

```sh
d="$CAP_WORK/adversary"
"$PY" -IBS -Werror report.py --plan "$d/plan" --pin "$(cat "$d/pin")" --output "$d/run"
```

## Trace and resource interpretation

Enabled workers set `TL_PATH_UNION_TRACE=1` only at preflight. The exact `DIAGONAL342` prefix includes mode, status, arms, candidates, scc_bytes, count_seeks, fill_seeks, edge_seeks, order_seeks and rows. I, T and V retain their previous suffixes. K uses T's `id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes domain_complete` followed only by `active_peak depth_peak bucket_peak stack_full`. Accepted K, T and I must agree on fill and adjacency probes. V can shift ordinary fill into survey seeks and avoid at most one adjacency seek per directed call.

For n positive candidate ranks, F is the byte sum of both leaf and upper levels of one hierarchical bitmap. Starting at n, repeatedly divide by 64 rounded up, count eight bytes per word and stop at one word. K reserves two such bitmaps, two bytes per leaf word for bucket heads, and 14 bytes per slot for rank, previous head and DFS frame. Capacity c is stack_bytes divided by 14, at most min(n, 65,535). Only one F remains during output. The charged component high-water is the maximum of ID construction, retained IDs plus search, and retained IDs plus F plus output. Cursor, caller and allocator costs are separate.

At 179,616 ranks F is 22,816 bytes and fixed K payload is 51,246 bytes. A zero-residual ID column would use 81,920 bytes. That leaves room for at most 65,386 slots before other charges. The actual charged cap may be lower. Do not interpret a reservation as measured stack use or process RSS.

A full private stack discards staged work. The ordinary evaluator can still return a matching answer. Read `diagnostic_admission` for stack_full, stack_full_correct, stack_full_memory_limit and stack_full_other. A pre-search refusal has no stack-full witness. An API memory limit is distinct from OS memory exhaustion. The pressure allowance preserves these failures in coverage. A failed activation or incorrect diagnostic outside the allowance blocks timing.

The stock CLI builds and verifies one four-order disk snapshot per profile. Both APIs check the exact triple count. Query timeout is 10 seconds plus 3 seconds of exchange grace. Startup allows 30 seconds. The cache target is 32 MiB with one Rayon thread, HTTP default workers and no statistics. Caps are 100,000 rows and 33,554,432 bytes. Embedded native time excludes typed export. HTTP native time includes a fresh POST and full drain. Observer time includes the exchange. Startup, validation and archival sit outside those clocks. Keep complete bodies and HTTP errors, worker receipts, raw clocks, peak RSS and all adverse signs. Percentiles use nearest rank. Serial throughput uses summed service time. The synthetic panels support no corpus-wide speed claim.
