# A 100 million triple test of shared indexes and ordered output

The adaptive object-star layout used **7.069 index bytes per triple**. It built faster than either native layout and used more peak memory during construction. Every full ordered export took longer than its six-index counterpart. These observations isolate numeric construction and permutation recovery. Query execution, join amplification, lexical ingestion, whole-store compression and HTTP performance remain separate questions.

## Results

The table uses one cold and one warm build per layout. Rates count millions of input triples per second of child wall time. GB means 10⁹ bytes. The export column sums four fresh processes per method, one for each order that passed the original gate for every method.

| Layout | Index B/triple | Cold rate | Warm rate | Cold peak RSS, GB | Cold sampled scratch, GB | Four warm exports, s |
|---|---:|---:|---:|---:|---:|---:|
| A, native V5 four indexes | 20.759 | 0.879 | 0.879 | 2.485 | 6.181 | 41.166 |
| B, native V5 six indexes | 31.877 | 0.560 | 0.551 | 2.512 | 7.292 | 52.720 |
| dual-stars:auto | 7.069 | 3.877 | 4.012 | 2.928 | 0 observed | 94.167 |
| dual-stars:plain | 13.834 | 3.502 | 3.634 | 3.309 | 0 observed | 104.440 |
| forward:auto | 8.068 | 2.058 | 2.081 | 2.887 | 0 observed | 123.426 |
| smallest:auto | 7.037 | 0.861 | 0.844 | 3.348 | 0 observed | 97.080 |

- **Storage and build time.** Compared with A and B, adaptive object stars used 34.05% and 22.18% of the index bytes. Cold construction throughput was 4.41× and 6.92× as high. Peak child RSS increased by 17.8% and 16.6%.
- **Representation choice.** Trying four layouts per predicate saved another 3,137,944 bytes (0.44%) over adaptive object stars. Construction took 4.50× as long cold and 4.75× warm. The plain object stars used nearly twice the bytes of the adaptive encoding. Plain still exported OSP and OPS a little faster on these trials.
- **Separate builder comparison.** A revised builder reused input order and assigned object ranks. Four fresh builds matched the same 706,883,848-byte image by full byte comparison. The revised executable reduced RSS from 2.928 to 1.619 GB in each cache condition but took 26.1% longer cold and 18.5% longer warm. This compares executable revisions including publication changes. It cannot isolate a single algorithmic step. Keep the paired runs separate from the six-layout measurements.
- **Recovery cost.** On SPO, PSO, POS and OSP, the adaptive object-star exports took 2.29× A and 1.79× B in aggregate. Across all six the measured totals were 155.097 s for adaptive object stars and 79.887 s for B. A's 67.777 s total includes two initially unverified exports. Within those six runs the adaptive layout spent 116.540 s in ordered iteration and file output versus 36.083 s for B. Its opening time was 38.171 s versus 39.597 s. Faster opening alone cannot close this gap.

There is one measured export per method and order. Effects of scheduling, host load and cache eviction may persist. The table gives observations on a deterministic projection and supports no sampling intervals, tail estimates or general ranking.

## Correctness and the original gate

The order driver returned **1**. Its original gate accepted **34 of 36** exports. All 36 producer processes exited zero. Both derived-order exports from A (SOP and OPS) emitted a scratch-directory warning. The zero-stderr rule stopped verification of each before the original driver parsed its scan statistics. We keep their diagnostics and the original `unverified` labels. The normalized warning was

```text
derived orders: no store scratch directory for <scratch>/<temporary>; large regroups spill to <scratch>
```

Fresh independent sorts later verified just those two **retained outputs** against the original projection. No producer was rerun for this check. Their timings remain diagnostic. The warning describes spill placement. It does not establish how many bytes spilled.

| Verification route | Candidate streams | Matched candidate bytes |
|---|---:|---:|
| Original, independent raw reference | 6 | 14,400,000,000 |
| Original, exact comparison with that order's verified first output | 28 | 67,200,000,000 |
| Post hoc, independent raw reference | 2 | 4,800,000,000 |

The original gate therefore covers 81.6 GB. Including the post hoc checks gives 86.4 GB, one charge per candidate, across 3.6 billion row appearances. The eight independent comparator invocations cover 19.2 GB of those candidates directly. None of these figures estimates device I/O.

The standalone comparator decodes the strictly increasing SPO source. For SPO it compares incrementally. For other orders it permutes columns, sorts numeric tuples in memory, checks all candidate fields and checks end of file. Later primary outputs undergo full file comparison with the first passing stream in the same order. The SHA-256 values in [proofs.csv](expected/proofs.csv) identify the candidate files. All six candidates agree within each order. SPO also matches the source digest. The equalities rest on the recorded full comparisons. Only the SPO source has its own input digest. The archive contains receipts, with the large images and outputs excluded.

## Replay the published measurements

Use Python 3.12 or later and its standard library from this directory. The scripts create fresh directories and refuse to overwrite an existing one.

```sh
set -eu
shasum -a 256 -c SHA256SUMS
work=$(mktemp -d)
python3 -IBS -Werror test_release.py
python3 -IBS -Werror replay.py "$work/recomputed"
diff -r expected "$work/recomputed"
```

The replay checks row order, coverage, byte accounting, cache observations, clocks, digests and witness connections. It recalculates every CSV in `expected/`. This checks the published receipts. Repeating a binary comparison requires the data and producers.

| File under `data/` | Meaning |
|---|---|
| [runs.csv](data/runs.csv) | All 60 child invocations in launch order. Includes cache counts, deadlines, wall and CPU time, wait4 counters, scratch samples and receipt hashes. The process status is independent of the verification gate. |
| [indexes.csv](data/indexes.csv) | Six disjoint image inventories and digests. Empty cells indicate inapplicable fields. |
| [builds.csv](data/builds.csv) | Twelve layout builds and four separately paired builds. The latter also passed a full file comparison. |
| [streams.csv](data/streams.csv) | All 36 output lengths, hashes, open and iteration times, gate decisions and links to original and later checks. |
| [references.csv](data/references.csv) | Eight independent comparator receipts with endpoint triples. Treat the numeric IDs as exact integers. |
| [pins.csv](data/pins.csv) | Digests for input, capture, source manifests, tools, drivers, plans and reports. A digest of an unavailable item records provenance only. |

In [build_ratios.csv](expected/build_ratios.csv) ratios divide the named trial by its listed baseline. Throughput is the inverse wall-time ratio at fixed volume. In [exports.csv](expected/exports.csv) `A_gate` labels each comparison against A. [order_summary.csv](expected/order_summary.csv) separates the four common primary orders from all six including the two holds. Totals sum integer durations, with throughput computed from total rows and total wall time. [coverage.csv](expected/coverage.csv) keeps comparator resource use separate from the producer.

## Repeat the experiment

### Input and arms

Use the systematic projection of the 1,253,567,798-triple WDBench SPO stream, preserving original numeric IDs. After input position i, the retained count is `floor((i*k + floor(n/2))/n)` with k = 100,000,000 and n = 1,253,567,798. Emit when that count increases. The resulting file contains strictly increasing triples, three unsigned little-endian 64-bit fields per row, no header, 2,400,000,000 bytes and 7,777 predicates. Verify SHA-256 `722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c`. The systematic projection changes degrees and can change locality. Its numeric IDs depend on the original store. Dictionary construction, ID assignment, sorting the input and sample extraction are outside the trials.

A stores SPO, PSO, POS and OSP and derives SOP and OPS. B stores all six compressed permutations. Both use the native library at `a04a73be0149d8581f341f524cc8740c47ddb5f5`. Each V5 index has a 56-byte header and 36 bytes of navigation per 256-row block. The first SPO payload, other permutation bodies, headers and navigation count once each. [storage.csv](expected/storage.csv) shows both the persisted benchmark bundle and the index alone. The latter deducts the 96-byte adapter envelope from A and B only.

The other four arms use TLRECT02. Per-predicate subject and object memberships share group IDs. Object stars group by object. Forward folds equal subject neighborhoods. Smallest picks minimum encoded bytes per predicate, breaking ties by mode number. The mode counts list subject stars, forward folding, reverse folding and object stars in order. Headers (24 + 32 per predicate), navigation and incidences sum to the entire image. Plain and auto use different column encodings. The complete index charge includes all TLRECT02 headers.

### Source checks and command forms

The source tools are separate. Check both TLRECT02 source manifests and their files, both V5 adapters and the independent comparator before compiling.

```sh
python3 -IBS -Werror prepare.py --sources "$original_rect" "$revised_rect" \
  "$build_adapter_rs" "$scan_adapter_rs" "$comparator_rs"
```

The captured Linux run used x86-64, kernel 6.8.0-149-generic, Python 3.12.3 and native rustc 1.100.0. Use the corresponding build recipes and measurement drivers with fresh regular output files. The following command forms show the timed children. Each command needs its own output path and scratch directory. Use the comparator separately after producer timing.

```sh
"$native_build" "$arm" build "$spo" "$image"
"$rect_original" build "$layout" "$spo" "$image" "$codec"
"$rect_revised" build dual-stars "$spo" "$image" auto
"$native_scan" "$arm" scan "$image" "$order" "$rows"
"$rect_revised" scan "$image" "$order" "$rows"
"$compare" "$spo" "$order" "$rows"
```

1. Use one boot. Launch one child at a time with `RAYON_NUM_THREADS=1`, `LC_ALL=C` and per-child `TMPDIR` and `TRIPLELIGHT_SCRATCH_DIR` pointing at the same fresh scratch directory. The recorded build affinity allowed CPUs 0 through 7. Apply a 13 GiB process address-space ceiling. Require more than 11 GiB available memory and 12 GiB free disk at each admission. Allow 900 s per build and 480 s per export or comparator.
2. Run the cold build block in the order of [indexes.csv](data/indexes.csv), then the warm block in reverse. Use the original TLRECT02 writer. Keep the first six images after verifying both hashes and sizes against the second block. In the separate pair compare source then revised cold and revised then source warm, each against the first adaptive object-star image.
3. Export in order SPO, PSO, POS, OSP, SOP, OPS. Number methods 1 to 6 in index table order. Start with 2,1,5,4,6,3 and rotate left once per order. Read the first-block images with the scan adapter and revised TLRECT02 reader. Output exactly 100 million tuples per file in requested field order. Preserve stderr and failures. Compare the first output against the raw reference and other outputs with that verified file. Keep any rejected output for a separately labelled investigation.

### Timing and resource boundaries

Before each build, prepare only the numeric source file. Cold uses fsync then `POSIX_FADV_DONTNEED`. Warm reads the file sequentially. Exports always warm just the image. Reference checks warm both the source and the candidate. Windowed `mincore` observed zero or full residency as appropriate on the first attempt in all 60 launches (4 KiB pages). This is a non-atomic start observation. CPU and device caches remain uncontrolled. Thirteen of 36 warm exports reported nonzero block input and seven reported major faults. File residency can change during execution, and the processes also access other files.

Child wall time starts before process creation and ends at `wait4`. It excludes cache preparation, driver-side hashing, equality checks and later reference runs. Builds include the numeric load, construction and persistence through file sync. The native load, construct and persist subclocks leave a small remainder that includes dropping the input vector. The revised writer also stages the image beside its destination. Export wall time includes reading and opening the image, validation, iteration, materializing the regular output file and teardown. The narrower scan clock includes ordered iteration and buffered output through flush. Neither export command requests a durable output sync. Native opening reconstructs index files in scratch. TLRECT02 opening loads and validates the image.

Peak RSS is the child high-water mark. Block and fault counters are raw Linux wait4 observations. Sampled scratch is the largest observed sum of allocated blocks under the scratch directory, polled at approximately 10 ms intervals with an additional final observation. This includes native restoration and any spill visible there. It excludes the image, adjacent staging, exported rows and driver artifacts. Brief or unlinked files may escape observation. A zero observation places no upper bound on transient writes.

### Recreate the public projection

For an auditor with the original restricted capture and its unpacked receipts, the transformation is

```sh
python3 -IBS -Werror prepare.py "$capture_dir" "$archive" "$work/projected"
diff -r data "$work/projected"
```

The preparation script checks both pinned digests, all 333 observation entries, schedules, commands, process records, stdout and stderr identities, boot consistency, non-overlap, admission, cache verification, image reuse and the later checks against the original holds. It exports selected fields only. Paths, machine identifiers, raw messages, wall-clock timestamps and host telemetry are excluded. The original archive is unnecessary for public replay.
