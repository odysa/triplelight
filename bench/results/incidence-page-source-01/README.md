# Replaying a page-priced RDF count plan

A logical read count treats a list of neighbors as a collection of interchangeable entries. A compressed layout can charge a whole block to fetch even one entry. This packet preserves an experiment that tests when charging the actual union of requested blocks changes which lists a query should read.

For each predicate, the target is the sum of the original subject degree times the original object degree over all edges. This is the bag count of an alternating three-edge pattern with a common predicate. One count is checked for every predicate. No graph or query service is bundled. The native executable is an experiment over an immutable numeric SEG generation.

See the [original worker guide](pageexec1281/README.md) for the candidate rules and the seven trace arms. The implementation is frozen at [the registered page source inventory](pageexec1281/src/SHA256SUMS). Three unchanged modules are recovered from the [margin source packet](../incidence-margin-source-01/README.md). Run the restore command before compiling. The published folder deliberately omits those duplicate files.

## What the block result establishes

Each aligned worker has a fresh bank per predicate. The bank issues 4 KiB file-relative reads and clips only the final file page. It counts each F/V read window once, including metadata reads, shared directory and payload pages, and sharing between forward labels and inverse slots. Membership predicted during planning is checked against actual worker reads. Compressed neighbors fetched by a window contribute to the byte bill. No unselected label or inverse position may inform planning. S/E degree reconstruction, headers, and cross-predicate reuse are outside the F/V metric. Whole-worker wall and CPU times include reconstruction. The observed byte count is an application read measure, distinct from storage device traffic.

An active piece has positive cost under the cheapest local single orientation. On one active piece the runtime compares every registered degree-class omission and strict-drop unit-slack corner, with the three original logical policies included. The price is exact for that candidate family at fixed observed addresses and nonnegative block prices. In particular, when one selected block meets both sides, it contributes once. With several active pieces, the kernel varies only the largest local-cost piece, holding the others at local. Original frame-wide policies remain eligible. Jointly varying several pieces can improve that answer. The method does not certify a global optimum in that setting.

The corresponding one-piece optimality argument assumes a fixed layout, fixed whole-list probes, public margins, and no additional incidence information from metadata, partial fragments or incidental reads. Widths and addresses of a physical compressor can depend on the data. The kernel uses them solely to price the candidate plans. The experiment cannot establish a lower bound for arbitrary decoders, adaptive probes, CPU time, alternate layouts or another SPARQL operator.

## Synthetic losses

Across 1,764 synthetic predicates, charging aligned pages produced these F/V requests in the original check.

| Arm | Entries | Requested bytes |
|---|---:|---:|
| Original region-relative reader | 55,095 | 208,056 |
| Aligned reader without planning | 55,095 | 4,640,768 |
| Planned mixed | 55,095 | 4,710,400 |
| Page | 58,922 | 4,608,000 |

The page plan reduced the aligned mixed byte bill by 102,400 bytes. The unmodified executable still requested substantially fewer bytes. Small frame boundaries can make file alignment expensive. Against direct there were 22 wins, 14 losses and 1,728 ties. The separate stress instrument exercised all 396 candidate corners. The [historical record](pageexec1281/README.md) includes the failed first stress build. The synthetic comparison makes no timing claim.

## Authenticate and restore sources

Run in this directory using CPython 3.12 or 3.14, Bash and shasum. Use physical absolute paths. Set `PK` to this source packet's independently retained SHA-256 of SHA256SUMS. The margin source is a required sibling and has its own fixed commitment. The scripts accept a separate `--margin-source PATH` if needed.

```bash
set -euo pipefail
umask 077
MS=489a8931d42adaee22d3b00502078e517948a4aba006cc7a0fa52c83da6a1e87
printf '%s  SHA256SUMS\n' "$PK" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
(cd ../incidence-margin-source-01 && printf '%s  SHA256SUMS\n' "$MS" | shasum -a 256 -c - && shasum -a 256 -c SHA256SUMS)
python3.12 -IBS -Werror release.py check "$PK"
python3.14 -IBS -Werror tests.py "$PK"
python3.12 -IBS -Werror release.py restore "$PK" "$FRESH"
```

Four historical Python files have a trailing blank line. Each corresponding
`.py.in` file omits that line. Restoration supplies the original LF bytes
before verifying both the worker inventory and the release inventory.
The five replay scripts in the top-level directory use one final newline.

The restore target must be absent. It receives the original `pageexec1281` and the sibling margin, solver and synthetic fixture sources. Nested manifests are checked byte for byte. The source-only tests use illustrative rows, no measured clocks, and no native process.

## Offline verification and receipt recovery

The separate [margin evidence](../incidence-margin-01/README.md) and page evidence packets must be authenticated by independently supplied commitments. `MP` identifies the margin evidence SHA256SUMS. `EP` identifies the page evidence SHA256SUMS. These are distinct from the two source commitments. Treat the margin packet as executable code. Verification authenticates it before running its supplied restore command. The historical trial gate uses Unix file APIs. No original binary or graph is needed for replay.

```bash
EVIDENCE="$(cd ../incidence-page-01 && pwd -P)"
python3.12 -IBS -Werror packet.py check "$PK" "$MP" "$EVIDENCE" "$EP"
python3.14 -IBS -Werror packet.py restore "$PK" "$MP" "$EVIDENCE" "$EP" "$RESTORED"
```

Both commands verify all inventories. Restore also writes the original sealed trace and time directories to an absent destination. The archived controls, solver and logical trace remain in the margin packet. To rerun the original audit explicitly, read `pins.trace` and `pins.time` from authenticated `receipts.json` as `A` and `B`.

```bash
KIT=0584e163493e513eee6dacd40e9271135917be6d70e3000d5460d2d6773239a3
python3.12 -IBS -Werror "$FRESH/pageexec1281/src/trial.py" audit "$KIT" "$RESTORED/trace" "$A"
python3.14 -IBS -Werror "$FRESH/pageexec1281/src/trial.py" audit "$KIT" "$RESTORED/time" "$B" "$RESTORED/trace" "$A"
```

`panels.tsv.gz` stores each frame's common forecast once. The original uniform, local and mixed traces supply the logical counters for their aligned counterparts. New pivot counters, bank totals, thresholds and choices are retained explicitly. `clocks.tsv.gz` stores the five phase clocks of each timed frame separately. The scalar receipt supplies the two input hash checks, process statistics, source commitments and failure inventories. No graph payloads, term identifiers, worker binaries, absolute host paths or private diagnostics appear in these projections.

Recovery recreates all seven trace tables and eight timed tables. It recomputes the registrations, prices, paired signs, worker reports and both stage inventories. Every byte must match the detached historical commitments. A separate check at publication compares each restored member directly with its original. This verifies a recorded run. A fresh native run is required to inspect the page layout again, check the worker's actual block membership or take new timings.

## Acquisition and publication

For fresh synthetic or real acquisition, follow [the registered instructions](pageexec1281/README.md) from `$FRESH/pageexec1281/src`. The original unmodified worker must be built separately. Original collection requires Rust 1.100.0 and 64-bit Apple Silicon Darwin. Full acquisition also needs the exact enrolled SEG generation and the companion histogram and solver receipts. Authenticate the same [margin evidence](../incidence-margin-01/README.md) and restore it as follows.

```bash
python3.12 -IBS -Werror ../incidence-margin-01/release.py restore "$MP" "$BASE"
HIST="$BASE/hist"
PLAN="$BASE/plan"
```

The margin receipt's `stages.hist` and `stages.plan` are the original `HPIN` and `PPIN`. Use all 8,604 predicates and retain every refusal. Timing follows trace admission. Each arm runs in a new process. Admission hashing changes cache state. First and reversed rounds remain separate, including negative outcomes.

For a completed real acquisition only, use `TRACE` and `TIME` for the two sealed folders and `A` and `B` for their independently recorded commitments. The destination must be fresh. Supply one `--failed STAGE FOLDER PIN` per failed attempt, using the SHA-256 of INCOMPLETE.sha256. The public record retains a bounded error category and the failed inventory. Private partial files remain local. The exporter cannot discover an attempt omitted from its arguments.

```bash
python3.12 -IBS -Werror packet.py publish "$PK" "$MP" "$TRACE" "$A" "$TIME" "$B" "$OUT"
```

Store the returned evidence commitment separately and run both offline commands on that packet before publishing. Both `--margin-source PATH` and `--margin-evidence PATH` are available for staging. The final public evidence directory is `incidence-page-01` beside this source packet.
