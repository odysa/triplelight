# Guarded projection on generated BI Q3

Compare the same six Q3 requests in four fresh processes per block. S uses clean #795 at `266f6f927afbfea2b918d85f82c35abbbf8e372b`. O runs the patched executable with the selector absent. J sets `TL_PAIR_FOLD=projection`. P sets `TL_PAIR_FOLD=prefix`. J and P use the same binary as O on each API. S/O measures the patch with the selector absent, O/J isolates projection with ordinary ranking, and J/P isolates prefix selection conditional on projection. The controls cannot isolate all changes to code layout.

## Live registration

Run this private kit from its sealed directory with Python 3.12 or 3.14 on LP64 macOS or Linux. Set `STOCK` and `TRIAL` to release directories with executable `triplelight` and `examples/embedded_bench`. Use the same compiler, release flags and feature choices for both. The HTTP binary needs the server feature. The embedded example runs in IDs mode. Set an absolute, new `WORK` under an existing private directory outside the kit. Set `D` to the study root and `PATCH` to the standalone 425 patch. Its default SHA-256 is `75bc5c62da3ae738b8454d09017c13d599a44921a141215640219b2af162a0c1`. For a separately approved revision, supply its independently checked `--patch-sha HEX`. Repeat `--history FILE` for additional immutable source inventories, cumulative diffs and build receipts. Verify source-to-binary provenance separately.

```sh
set -eu
umask 077
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py
pilot() { python3.12 -IBS -Werror study.py "$@"; }
pilot calibrate > "$WORK.calibration"
pilot freeze --work "$WORK" --stock "$STOCK" --trial "$TRIAL" --patch "$PATCH" \
  --bsbm "$D/pair201/bsbmsrc02/base" --bi11 "$D/pair201/bi11src/base" > "$WORK.seal"
PIN=$(cat "$WORK.seal")
pilot validate --work "$WORK" --seal "$PIN" > "$WORK.validation" || test "$?" = 1
V=$(cat "$WORK.validation")
pilot report --work "$WORK" --seal "$PIN" --validation "$V" > "$WORK.preflight.json" || test "$?" = 1
pilot run --work "$WORK" --seal "$PIN" --validation "$V" > "$WORK.receipt" || test "$?" = 1
T=$(cat "$WORK.receipt")
pilot report --work "$WORK" --seal "$PIN" --validation "$V" --receipt "$T" > "$WORK.report.json" || test "$?" = 1
```

Keep all three seals separately. Exit 0 means strict success, 1 means only the uniform historical Q4 miss qualifies the separate Q3 comparison, 2 rejects qualification. An exception, absent seal or empty file invalidates that stage regardless of exit code. The next stage verifies all required identities independently. Diagnostic failure halts timing. Preserve failures, never overwrite or repeat. A sealed failed stage can still be graded with its seal. For an interruption, run `report` without the missing seal, retaining `--seal` and any earlier stage seal. This records unverified or blocked slots and cannot authorize effects. `pending_or_blocked` includes the 1,024 future assignments when only diagnostics have run.

Allow 1,572,492,616 bytes for the backing images plus sidecars, evidence and binaries. Capture makes a single detached, digest-verified private clone of each six-file base with independent inodes using macOS `/bin/cp -c` or file copies on Linux. Worker snapshots hardlink only the read-only private clone. They never link to the original files. Each database has a separate writable directory and generation metadata. Original files remain untouched. Keep `scratch/` through both stages. It is dispensable for sealed offline replay. The registration, both start and stage records, all captures and this sealed kit suffice for replay without binaries, data, builds or network access.

## Panel, verification and regression rules

* The historical suite name `bsbm` denotes generated BI scale 1 with 9,207,080 triples. `bi11` denotes scale 11 with 101,277,080 triples. These are distinct from captured BSBM Explore. [Input pins](inputs.json) identify the six files per scale. [Fixtures](fixtures.json) bind subject data, requests and Jena responses. The three official requests are Q1, Q3 and Q4, each with ten ordered rows. The ordered typed comparison retains variables, datatype, lexical spelling, multiplicity and missing cells. [The oracle](oracle.py) also computes Q3 independently from the twenty generated review rounds and checks both decimal IRI cutoffs.
* A separate scale-1 guard emits two Q3s, a shifted overlapping-window Q3, two score-only ties (zero and error), an unbound score with a group tie breaker and two group-only orders, ascending OFFSET 3 and descending. Its references use generator arithmetic. Tie slices test preservation of the ordinary executor's encounter order, a stronger requirement than SPARQL guarantees for unspecified ties. A first-appearance scan of decimal review IRIs with the closing bracket reconstructs the ordinary column order. Historical mode 1 failed these two cases. No Jena claim for guard variants. The full unranked census, other datasets, mixed literals, overlays and budgeted queries lie outside this pilot.
* All original and diagnostic answers require exact agreement. Scale-11 Q4 is a registered negative. The archived wrong answer in `prior-q4.json` has ordered digest `a9ed64f2aedafa085a07f054e96e6bbcc34f64c73819784f331c158cb1defcad`, against Jena's `2be062a4256cd3dc9b85e0b724000af8d74edb9ce34e427fc168a1a85edb8094`. Uniform recurrence remains a strict failure on every such request. It withholds Q4, whole-workload time and RSS ratios there. Absolute clocks and process RSS remain visible. Mixed outcomes, new wrong hashes, other answer misses, absent traces, failed launches and unverified calls withhold all ratios.

## Measurement boundaries

Each primary session issues Q3 six times, Q1 once, Q4 once, then the identical eight requests again. One traced replica per arm, API and scale runs the same schedule. Eight further traced guard sessions at scale 1 issue eight guard requests twice. That makes 24 diagnostic starts (384 calls) followed by 64 uninstrumented starts (1,024 calls). If the historical Q4 discrepancy recurs, expect 16 failed diagnostics and 64 failed timed slots. Keep the controls in all assignment counts.

All starts run serially with four Rayon threads, a 6,144 MiB snapshot cache, no explicit query memory budget and optimizer statistics ready. This is unsuitable for a memory-constrained host. Controller deadlines are 450 s per worker, 300 s HTTP readiness and 90 s socket timeout. The server uses its normal loopback worker pool. No concurrency or sustained-throughput claims.

| Block | Embedded IDs | HTTP | Database state |
|---|---|---|---|
| 1 | S O P J | J P O S | Fresh, no statistics sidecar |
| 2 | O J S P | P S J O | Reopen matching block-1 database |
| 3 | J P O S | S O P J | Fresh, independent store metadata |
| 4 | P S J O | O J S P | Reopen matching block-3 database |

IDs precede HTTP in blocks 1–2. Blocks 3–4 invert that order. Each arm occupies each position once per API and scale. Each ordered adjacent pair occurs once within rows. Each opening condition has two mirrored rows. Each arm uses a new process, including on reopen. Embedded starts verify a newly written statistics file against its header, manifest and payload hash before reopen and require it unchanged afterward. The example does not expose the internal stats origin. The read-only HTTP server rebuilds statistics every time. Reopen there measures another start over the same image. Neither kind of fresh start controls OS page residency. Prior hashing and scans can warm the pages.

Rust reports native ID execution through full row consumption, excluding JSON export and drop. The drop tick is retained. Rust startup uses the example's open-and-statistics duration. HTTP measures a fresh loopback POST through complete receipt. Readiness spans launch through the statistics-ready marker with a 25 ms polling interval. Peak RSS comes from the individual process wait record. It includes data opening, statistics, both sweeps, serialization and controls.

[The diagnostic gate](events.py) requires ordinary column requests, first-touch dense fallback, construction on the second Q3 and subsequent hits. J and P must admit equal pair rows, bytes and statuses. P uses its lexical shortcut on scale-11 Q3 and the eligible single-score and group-only guard requests. Scale-1 Q3 and overlap use ordinary ranking. Score-only slices and Q1/Q4 bypass the pair. Pair resident bytes include ordinary columns. Predictions at admission are 16,995,476 bytes at scale 1 and 109,155,468 at scale 11 including 3,552,772 and 38,752,772 projection bytes respectively. Resident deviations remain visible. Traces establish routes only in diagnostic processes.

Primary comparison is cumulative time through six Q3 calls at scale 11. Report first call, second including construction, cumulative first two and first six, median calls 3–6 and corresponding repeat metrics. Retain ready time, open-plus-first, open-plus-six, cumulative twelve Q3 calls, Q1 controls and each raw clock. Above one favors the denominator for paired elapsed or RSS ratios. Each API, scale and opening condition retains both block ratios, their geometric mean and all losses. Two mirror pairs per full panel support descriptive comparisons only. Record background activity before interpreting the timing. This pilot does not authorize enabling any optimization by default.
