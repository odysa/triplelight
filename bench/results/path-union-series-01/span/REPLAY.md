# Reproduce the evidence

## Read the design first

The [acquisition kit](evidence/synthetic01/README.md) and [profile matrix](evidence/synthetic01/profiles.tsv) are the original frozen materials. Registration covered all 17,892 calls. S is stock. U is the patched executable with the selector absent. The seven opt-in layouts use that same patched binary.

| Arm | Layout | Candidate and search policy |
|---|---|---|
| P | packed | Two scans, wide ranks and successor links |
| C | compact | Two scans, compact cycle marks without successor skips |
| B | single | One scan followed by P's search |
| A | adaptive | One scan, narrow ranks through 65,535, joint stack growth |
| L | plain | Raw IDs, compact state, frames moved before active ranks |
| I | bits | L plus a hierarchy over undiscovered ranks |
| T | span | Packed blocks, indexed membership and reuse of the hierarchy for result order |

Each profile received 18 fresh diagnostic workers, one per API and arm. Only the small and expanded profiles received timed workers. An 18-block Williams design balances all nine positions and all 72 ordered neighboring pairs twice per API. Matched workers see the same eleven-query permutation. The next block reverses it within each pair. Each process repeats its first traversal. Diagnostics enable activation and reservation markers. Timed calls prohibit markers, so their mechanism is inferred from the matched diagnostics.

The stock loader built a four-order external snapshot per profile and verified it separately. One serial client used a 32 MiB cache target, one Rayon thread, a 10 s engine timeout, 100,000 rows and 32 MiB maximum responses. HTTP disabled statistics. Readiness included a count probe. The Mac snapshots [before](evidence/before-run01) and [after](evidence/after-run01) show `fseventsd` at 98.8% and 99.3%, and `WindowServer` at 75.8% and 78.0% in per-core terms. These endpoints establish background activity without quantifying its effect on individual requests.

## Read the results

* [Coverage](coverage.tsv) separates successful answers, refused answers, accepted optimizations, private declines, correct fallbacks and absent markers. Among 3,636 diagnostics, 104 private declines preceded refusals. The other 72 refusals came from S and U. No declined path returned an answer. The original report calls unreturned answers `failed`. A refusal earns no correctness credit.
* [Pressure](pressure.tsv) covers all 504 challenge calls including ample-budget controls. Each of L, I and T accepted and answered all 56 challenges. This includes 65,535 and 65,536 candidates at depths two, 256 and 8,194. A prefix with `domain_complete=0` is a lower bound. P and C report requested SCC bytes. The other layouts report peak accepted charges. [Footprint](footprint.tsv) separates search arrays from T's component peak. Diagnostic control rows do not enter the chart.
* [Clocks](clocks.tsv) gives nearest-rank p50, p95 and p99 over 198 calls per arm and cell. Serial QPS divides calls by summed seconds. Worker peak RSS covers both passes and should never be summed across them. Embedded `ids_ns` ends before export. `http_ns` covers a fresh POST through response drain. Observer `wall_ns` includes exchange and export. These clocks exclude startup, verification and archiving.
* [Block sums](blocks.tsv), [36 pairwise contrasts](contrasts.tsv), [label effects](labels.tsv) and [all observed regressions](regressions.tsv) preserve both clocks. Each contrast is the geometric mean of the first arm's time divided by the second's across 18 matched blocks. Faster blocks count ratios above one. Regressions list all case ratios below one for that orientation. [Overview](overview.tsv) isolates native cells. A label is a template repeated across blocks. The two APIs and passes offer related observations of the same graph and query.

## Check the answers or rebuild the tables

`verify.py` reads all assignment, launch, response, event, clock and summary receipts. Add `--full` to regenerate synthetic inputs, recompute independent graph and order witnesses and verify typed results. Add `--output NEW_DIRECTORY` to save the verified tables and SVG. Both modes run offline. The independent projection can also be checked on its own from the package root.

```sh
cd evidence/independent
python3.12 -IBS -Werror captures.py \
  --index ../registration.json \
  --index-sha256 d5bc19c4a0141bd825f576d08766cf82145b34f941ca714ab57cc20cf25a0616 \
  --archive ../truth01 \
  --archive-sha256 15e0504da4dddf3e78551d83e91ad5bd94a87af1a58d1c23802c98450e2f2bc1 |
  cmp - ../truth01.json
```

The [independent checker](evidence/independent/README.md) evaluates graph membership with iterative Kosaraju and verifies path witnesses edge by edge and per-mode accounting. It reuses 72 distinct archived strict Jena ARQ 5.4.0 executions from the earlier registration 02, restricted to matching graph, case and query commitments. There were 15,708 direct agreements plus 144 legal unordered slices that differed in bag from ARQ. The 40,960-candidate and rank profiles have no ARQ comparison. Every 503 refusal required the actual memory-limit body. No timeout was reclassified.

## What survives redaction

The local [preregistration commitments](evidence/PRE01) and [final manifest](evidence/VERIFIED01) are preserved. The original matrix digest was `f0e2f9af8434e681a59f27f107eb68ed8fe5c985e491a4ca996c18bc386c8c7f`. The public index retains every private plan pin but uses symbolic executable paths. The [source list](evidence/synthetic01/SOURCE.sha256), [patch digest](evidence/synthetic01/PATCH.sha256) and [build commitments](evidence/release01/SHA256SUMS) identify the experiment. A fresh native run requires separately built executables.

For each profile, `evidence/<profile>.json.gz` contains a UTF-8 JSON object. Its `files` map includes the plan, cases, setup and worker records, original `samples.jsonl` lines, stderr markers, and the complete producer `report.json` with per-case quantiles and ratios. The `original` map retains digests of transformed or omitted records. Answer and error bytes are deduplicated in `evidence/truth01/<profile>.json.gz`, encoded in base64 under `bodies` and `errors`. Both independent interpreter replays matched [the stored report](evidence/truth01.json) byte-for-byte.

[The exporter](packet.py) removes machine paths and child IDs and retains UTC timestamps from worker host records. Directory placeholders have equal byte length to preserve trace offsets. Graphs regenerate from source. Native binaries, stores and host records remain outside the packet. The private manifests commit to originals. The public seal permits checking the redacted packet and cannot independently prove the original machine identity.
