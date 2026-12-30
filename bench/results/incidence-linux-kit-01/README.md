# Reproduce the Linux index and permutation experiment

This driver measures construction from an existing numeric SPO projection and the cost of exporting complete physical orders. The [published measurements](../incidence-linux-01/README.md) include a separate arithmetic replay that needs no graph. This directory supplies the acquisition procedure for a fresh Linux run. Its tests use four synthetic triples.

**Keep the primary gate visible.** In the [original run](original-summary.json), every producer exited zero. The gate accepted 34 of 36 exports (81.6 GB). The native four-index control emitted a scratch-directory diagnostic on its two derived orders. Independent sorts subsequently matched both retained files (4.8 GB). The primary stage still exited 1. Matching all 52 historical output digests includes 16 construction images and does not imply that all primary gates passed.

## Verify the package offline

From this directory use CPython 3.12 or 3.14 on Linux or macOS.

```sh
sh verify.sh
```

This checks [the seal](SHA256SUMS), restores all seven historical Python files byte for byte, and runs the synthetic workflow in fresh temporary directories. Test copies substitute a four-row input, mock health, cache, resource control and producers. They exercise both clean and held runs, timeouts, altered entries, failed references, mismatching builds, rejected cache preparation and partial post hoc failure. No compiler, service, real cache changes or benchmark files are needed. Only the fresh Linux acquisition runs actual kernels.

## Prepare the five executables

Set `WORK` to an existing writable directory outside the source trees. Use absolute paths. Every output directory below must be new. The native readers require a local TripleLight tree `V5_SOURCE` at `a04a73be0149d8581f341f524cc8740c47ddb5f5`, a prefilled Cargo cache for the locked dependencies, the installed Rust 1.100.0 toolchain, a linker and POSIX patch. Use the [history kit](../incidence-history-01/README.md) and [native kit](../incidence-native-01/README.md) from the same release.

```sh
set -eu
umask 077
export RUSTUP_TOOLCHAIN=1.100.0
python3 -IBS -Werror ../incidence-history-01/restore.py "$WORK/history"
python3 -IBS -Werror compile.py "$WORK/history" "$WORK/tools"
python3 -IBS -Werror ../incidence-native-01/prepare.py "$V5_SOURCE" "$WORK/readers" --build
```

[compile.py](compile.py) verifies the src04, src10 and comparator manifests before and after building. The standalone recipe uses Rust 2024, optimization level 3, one code generation unit and warnings as errors. Both Rust test suites run serially and the comparator runs its own boundary tests. Keep the plan, command logs, return codes and final binary receipts. This is a reproducible build recipe. The historical standalone compiler invocations were absent from the receipts. Source equivalence is checked by hash. Compiler paths and build settings can change binary hashes.

The native kit prepares several readers. The Linux driver uses only `base/cycle` for construction and `scan/cycle` for ordered exports. It checks their consumer digests, common library receipt and local executable hashes. A uses four V5 indexes (SPO, PSO, POS, OSP) and derives SOP and OPS. B stores all six independently. Neither arm uses the prototype TLRECT02 reader.

## Supply the numeric source

Follow [Linux sample from native IDs](../incidence-raw-kit-01/README.md#linux-sample-from-native-ids) to prepare `sample100.spo` from the 1,253,567,798-triple WDBench variant. That input recipe uses its own source revision. Preserve native IDs and the systematic sample over the whole SPO order. Every record is three little-endian unsigned 64-bit integers. The measurement driver enforces 2,400,000,000 bytes and SHA-256 `722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c`.

```sh
SPO="$WORK/sample100.spo"
python3 -IBS -Werror ../incidence-raw-kit-01/raw.py check linux100 "$SPO"
```

The denominator is 100,000,000 triples. Construction excludes parsing, dictionary creation, global ID assignment, initial sorting and extraction. The index-only comparisons deduct 96 bytes of benchmark framing from each native bundle. Images retain that framing during timing and hashing. These measurements cannot establish end-to-end RDF ingestion, whole-store compression, SPARQL joins or HTTP latency.

## Run once on an isolated Linux boot

Use a scratch volume supporting hard links, Linux file residency checks and executable files. A child is admitted only with over 11 GiB available RAM and 12 GiB free on the work volume. Plan additional headroom. Two complete sets of images occupy 17,728,803,116 bytes before deduplication. Each retained export adds 2.4 GB. Repeated failures can retain every export. Do not run other experiments concurrently.

```sh
rc=0
python3 -IBS -Werror run.py --source "$SPO" --native "$WORK/readers" \
  --tools "$WORK/tools" --out "$WORK/trial" || rc=$?
python3 -IBS -Werror report.py "$WORK/trial"
printf 'Acquisition exit %s\n' "$rc"
```

Keep `rc` as the acquisition result in automation. The report command checks the receipts and shows the outcome even after a rejected trial. The driver returns 0 only on primary success with all historical output fingerprints. A gate failure returns 1. A completed primary pass with differing output fingerprints returns 2. For launch or configuration errors inspect stderr and `aborted.json` if created. Use a new output directory for any later run.

### Schedule and boundaries

1. Build the six arms from cold source pages in this order, numbered from 1. A, dual-stars auto, forward auto, smallest auto, B, dual-stars plain. Reverse the sequence for the warm block. The four TLRECT02 arms use src04. Match lengths, digests and all bytes of each pair before removing the six fresh warm duplicates.
2. Compare src04 and src10 adaptive object-star builders in that order cold, then reversed warm. Each fresh image must match the first cold object-star image byte for byte. Keep these paired timings separate from the original matrix. Both the algorithm and the publication path changed.
3. Use only the first six images. Open with the native scan adapter or src10. Export SPO, PSO, POS, OSP, SOP then OPS, each from a warm image. Start in method order 2,1,5,4,6,3 and rotate left one position for each new order. Materialize every ordered tuple in a fresh regular file. The first accepted stream in each order goes through the independent comparator. It validates the sorted raw source and compares SPO incrementally or sorts the requested numeric permutation in memory. Each subsequent passing stream must equal that verified file byte for byte.
4. Keep rejected streams and the original verdicts. Only the historical pair of stderr holds can enter the additional check. It requires the precise warning pattern, five matching peers per order and unchanged receipts and file digests. It checks the original files with two more independent comparator calls. It never reruns a producer or upgrades the original gate. Both checks must finish to earn the separate post hoc count.

The historical drivers set a 13 GiB per-process address-space ceiling and use one Rayon thread, C locale and fresh child scratch directories. The build limit is 900 s and export and comparator limits are 480 s. The original x86-64 Linux run recorded eight CPUs in its affinity mask. No CPU affinity or system-wide cache reset is imposed here.

Cold input preparation uses file sync and `POSIX_FADV_DONTNEED`. Warm preparation reads the file sequentially. Each start must show all or zero resident pages as requested in a windowed `mincore` check within four attempts. The reference process warms both the raw input and the candidate. File residency can change after the observation.

Child wall time runs from before process creation to `wait4`. It excludes file-cache setup, driver hashing and separate comparisons. Build persistence includes file sync. Exports include materialization through buffered flush without a durability sync. Native opening restores files to scratch. Peak RSS is the child high-water mark. Temporary usage samples allocated blocks under scratch roughly every 10 ms and at exit. The sampler excludes the output, adjacent staging files and invisible or missed allocations.

## Inspect the evidence

- `summary.json` preserves driver exits, pair checks, producer gates, independent checks and separate matched-byte totals. `producers.csv` accounts for all 52 planned slots including skipped, incomplete and rejected work.
- `children.csv` lists recorded process attempts, including independent comparisons. The original `run.json`, stdout, stderr, plans and verdicts contain the detail needed to investigate failures. Treat local run directories as private. They include paths, boot and process metadata.
- [history.json](history.json) binds the [historical templates](historical/) to the published SHA-256 anchors. The original `steps.py` is recovered from `builds.py` with its two exact command-override edits. The wrapper supplies fresh paths, binary identities and a boot value. It records new driver receipts and adds full comparison before warm duplicate removal. It uses the freshly measured object-star digest as the alignment target and separately checks historical image and export fingerprints.
- The original archives, source graph, compiled binaries and large output files are excluded. The new wrapper was tested with synthetic processes. Its report reader was also checked against the original receipts. No new 100 million triple performance result is claimed.
