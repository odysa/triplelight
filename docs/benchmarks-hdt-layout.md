# HDT construction and layout experiment

This is an experiment protocol. All configurations use the same trusted
[derived WDBench graph](../bench/vldb/hdt/README.md) with 1,253,567,798
triples, 364,803,889 source codes, one language-tag substitution and 54
IRI substitutions. Code counts include aliases. Keep the source HDT and
the existing reference snapshot immutable. Run one import at a time in
an otherwise idle Linux allocation. Preserve results from every attempt.

```mermaid
flowchart LR
  subgraph Before
    A[HDT import] --> B[Elapsed time and peak RSS]
    A --> C[Native verify]
  end
  subgraph After
    D[Hash HDT and verify cache residency] --> E[One fresh import]
    E --> F[Live resources and actual construction decisions]
    E --> G[Inventory, POS debit audit and dictionary check]
    G --> H[Verify cache residency and run native verify]
    H --> I[Independent ordinal and manifest checks]
    I --> J[Paired query experiments]
    F --> K[Offline receipt replay]
    I --> K
  end
```

## Freeze and run

Register the full source hashes of current main and the candidate, the
host, toolchain, binary hashes, arm sequence, query workloads and timeout
policy **before** measuring. Use separate clean source and build trees.
Build both binary pairs with the same flags and locked dependencies as
the [HDT import](../bench/vldb/hdt/README.md). Run the driver from one
frozen protocol tree for both. Python 3.11 or later, Linux procfs and
libzstd 1.4 or later are needed. The two path arguments for the source
HDT and the old snapshot may be on other filesystems.

The first paired block can run `main build integrated integrated build main`
if the time budget permits. Each command accepts one new output
directory. For a candidate build use a candidate arm, its binary
directory and the associated full commit hash. Each directory must
contain the matching `triplelight-import-hdt` and `triplelight` executables.

```sh
python3 -B bench/vldb/hdt_layout.py main "$main_bin" "$hdt" "$reference" "$root/01" \
  --revision "$main_revision"
python3 -B bench/vldb/hdt_layout_check.py "$root/01" --main-revision "$main_revision"
python3 -B bench/vldb/hdt_layout.py build "$candidate_bin" "$hdt" "$reference" "$root/02" \
  --revision "$candidate_revision"
python3 -B bench/vldb/hdt_layout_check.py "$root/02" --main-revision "$main_revision"
```

The resulting store in `OUTPUT/data/store` stays available for query
experiments. Before starting the next arm, complete those experiments,
check the receipt, archive its files and verify the archive. The driver
leaves cleanup to the campaign owner. Only the disposable `OUTPUT/data`
of that attempt can be reclaimed. Always retain `receipt.json`, both
`*.jsonl.gz` sample ledgers and both `*.log` files when present, including
partial files. Record an externally interrupted job as incomplete even
if the last atomic receipt predates the interruption.

```sh
python3 -B bench/vldb/hdt_layout_check.py --panel --main-revision "$main_revision" \
  "$root/01" "$root/02" "$root/03" "$root/04" "$root/05" "$root/06"
python3 -B bench/vldb/hdt_layout_check.py --failures "$incomplete_attempt"
```

Panel replay requires a mirrored sequence of distinct first-half arms
including main. It checks chronological non-overlap, a single boot and
kernel, matching protocol hashes, distinct main and candidate importer
binaries, a consistent candidate revision, repeated output identity
and verified zero page residency before both import and native verify.
The commit hash is supplied by the campaign owner. Match binary hashes
against the preregistered build log separately. Keep mixed-residency
runs in the ledger and report them separately using ordinary replay.

## Controls

The driver clears inherited `TL_*` and `TRIPLELIGHT_*` settings. All
imports use one index worker, four Rayon threads, `TL_FAST_V5=0` and
`TL_BUILD_TRACE=1`. The old importer may ignore tracing. The candidate
emits one line per relevant stage describing actual code width, term
runs, permutation tape sizes, merge width and fallback. The clocks
include this instrumentation.

| Arm | Construction | Published layout |
|---|---|---|
| `main` | Separately built pinned main | Original four V5 indexes |
| `control` | Candidate with experiments disabled | Same as main |
| `codes` | Four-byte source translation | Same as main |
| `terms` | Front-coded term runs and direct dictionary | Same as main |
| `plain` | Reuse sorted SPO tape with raw pages | Same as main |
| `packed` | Reuse sorted SPO tape with adaptive pages | Same as main |
| `build` | Codes, terms and packed together | Same as main |
| `adaptive` | Ordinary builder | Adaptive frames on all orders |
| `shared` | Ordinary builder | V5 with POS references into OSP |
| `combined` | Ordinary builder | Adaptive frames and shared POS |
| `iri` | Ordinary builder | Combined plus IRI compression |
| `priced` | Ordinary builder | Combined plus 64 bytes per donor call |
| `layout` | Ordinary builder | Combined plus IRI compression and donor price |
| `integrated` | Same as build | Same as layout |

The short panel compares construction under fixed published bytes and
physical choices under fixed construction. It cannot isolate the effect of
each switch or interactions. Additional arms are needed for those claims.
Report `pos_fallback`, borrower counts and `construction_fallbacks` even
when native verification succeeds.

## Measurement boundaries

The outer source hash and reference checks precede timing. The importer
also hashes the file internally as part of its measured substitution
guard. The driver requests eviction and probes with Linux `mincore`
up to three times. Zero observed pages describes the sampled file
cache on this host. It gives no information about storage-device caches.
Each verification uses a separate 128 MiB cache budget, an explicit
scratch path, its own eviction probes and an independent wall clock.
Inventory, independent validation and subsequent queries stay outside
both clocks.

The import and native verification deadlines are 5,400 and 3,600 seconds.
The disposable filesystem must start with more than 60,400,000,000 free
bytes. A sampled total above 56,400,000,000 bytes is marked in the
receipt. Below 4,000,000,000 free bytes, or at the phase deadline, the
monitor requests termination and escalates to a kill after two seconds
if the child remains live. These sampled thresholds can overshoot.

Each trace records elapsed nanoseconds, allocated output bytes, named
temporary bytes, open unlinked bytes, their pointwise sum, free bytes,
RSS and Linux process read/write bytes. Snapshots are sampled after a
100 ms wait between scans. Replay reports the largest gap. Count regular
files by `st_blocks * 512` once per device and inode. A final basename
under `data/store` counts as output. The same name in the private sort
directory counts as temporary. The temporary peak is the maximum of
named plus unlinked bytes **at each sample**. Sampling can miss short
peaks or combine file observations taken during one scan. The
temporary-to-store ratio divides this sampled peak by the sum of final
file lengths, including dictionary, directories and manifest.

`wait4` reports child CPU and peak RSS across its threads. The driver
uses `waitid` with `WNOWAIT` to read final `/proc/PID/io` counters before
reaping. Linux read/write byte counters describe process I/O accounting.
Logical bytes requested, block operations, cancelled writes and cache
effects are distinct. Sample ledgers and logs are outside the measured
store directory.

## Independent checks and limits

Every ordinary-construction output with unchanged physical choices must
match the known file hashes. The term audit checks all decompressed
dictionary blocks when IRI compression changes physical bytes. It
permits only smaller compressed IRI payloads, with identical normalized
blocks and boundaries. The independent Python reader checks full index
directories, reconstructs both manifests and compares 512 stratified
two-block windows per order with seed 44. This checks 1,024 frames and
262,144 rows per order, in addition to full native verification.
Ordinal sampling alone cannot certify all rows.

For every POS frame, price its own payload plus every entire OSP donor
frame requested on a miss, adding 64 bytes for each additional read
call. A descriptor spanning two contiguous donors makes one call. The
comparator is the V5 POS payload length at that **logical rank**.
Report violations, largest excess and total excess for unpriced arms.
Reject any priced-arm overrun. The model excludes directories, file
cache, cache reuse and CPU. It gives no latency guarantee.

```sh
python3 -B -m unittest discover -s bench/vldb -p test_hdt_layout.py
python3 -B -m unittest discover -s bench/vldb -p test_check_packed.py
ci/deslop.sh
```

On Apple Silicon with Homebrew, set
`DYLD_FALLBACK_LIBRARY_PATH=/opt/homebrew/lib` for the dictionary
decoder tests if libzstd is outside the default search path.
The two procfs tests run only on Linux.

On Linux, reading another process's I/O counters can fail even for a
direct child. A missing read/write pair is recorded as two JSON nulls.
Sample maxima use only observed pairs, including genuine zeros, and
remain null if no counters are available. The sample after process exit
covers disk usage only. The child is still reaped and the phase preserved.
A successful import or deep verification must include all six unsigned
process counters taken before reaping. The failure replay accepts an
explicitly unavailable final observation. The publication replay rejects
it. Counts from wait4 remain separate.

[Mirrored experiment plan and independent gate receipts](../bench/results/hdt-mirror-v1/)
