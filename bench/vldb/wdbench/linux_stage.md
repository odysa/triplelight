# Replay Linux HDT import and verification resources

[linux_stage.py](linux_stage.py) measures one foreground process in a fresh
Linux scope. [linux_stage_pack.py](linux_stage_pack.py) joins the build and
deep verification of each store. It exports a gzip archive of selected
observations and prints a summary computed from those observations.
Public replay uses Python 3.11 or newer, this directory and its pinned
[graph mapping](variant.json). It needs no engine, RDF files or network.

## Prepare private evidence

Keep a separate directory per measured arm. Each build must have its own
successful verification, actual stage receipts and file inventory. A query
run that reuses a prior store does not supply a second build observation.

| Private file | Evidence required |
|---|---|
| `build.json`, `verify.json` | Original schema 1 Linux stage collector outputs for the same store |
| `build.log` | Importer output including stderr, the mapped substitution count, all four domains and the predicate group and triple counts |
| `verify.log` | One successful verification marker and, for older build receipts without `published_bytes`, a complete inventory with one `FILENAME N bytes` line per file |
| `hdt.sha256` | SHA-256 of the pinned `wdbench.hdt` input |
| `bin.sha256` | SHA-256 of `triplelight-import-hdt`, `triplelight` and `wdbench-ids` |
| `importer.sha`, `worker.sha` | Matching full lowercase Git revisions with a final newline |
| `store.sha256` | SHA-256 of `MANIFEST`, `dictionary.unified`, `spo`, `pso`, `pos`, `osp`, plus `values` when present |
| `MANIFEST` | Exact four-order RDFSNAP6 or RDFSNAP8 manifest |
| `sample100.sha256` | Optional SHA-256 of `sample100.spo` for the baseline when passing `--sample-log` |

Checksum lists use GNU `sha256sum` syntax. The importer checks the mapped
WDBench HDT for DOI `10.5281/zenodo.13741626`. Its 1,253,567,798 input triples
form the denominator of build throughput. The collector selects one index
worker and a 128 MiB verification cache. Run both stages on the same boot
with equal CPU affinity counts, Rayon settings and cgroup memory limits.
In a multiarm archive these checks also apply across arms. The measured
intervals must be disjoint.

## Collect a baseline from source

Use a Linux account with user scopes, writable cgroup v2 memory controls
and readable `memory.peak`. The commands below assume Bash, GNU coreutils,
Python 3.11+, Rust 1.100.0, eight available CPUs, and room for the HDT,
the final store, a second source checkout, build products and scratch.
Use a private absolute directory `$WORK` with the pinned file already at
`$WORK/wdbench.hdt`. Choose a fresh `run` directory. Run from the checkout
containing this guide. The engine is built separately at the measured
revision. A rebuild may produce different executable digests.

```bash
set -euo pipefail
umask 077
tool="$PWD/bench/vldb/wdbench"
base=e7110ab72614d89283e0318f4a3519232be670b6
job="${WORK:?}/run"
mkdir "$job"
mkdir "$job/bin" "$job/evidence"
A="$job/evidence"
git worktree add --detach "$job/engine" "$base"
(
  cd "$job/engine"
  export CARGO_TARGET_DIR="$job/target"
  cargo +1.100.0 build --release --locked --features server --bin triplelight
  cargo +1.100.0 build --release --locked --manifest-path bench/vldb/hdt/Cargo.toml
  cargo +1.100.0 build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
  cp "$CARGO_TARGET_DIR/release/"{triplelight,triplelight-import-hdt,wdbench-ids} "$job/bin/"
  git rev-parse HEAD > "$job/bin/sha"
)
for name in importer worker; do cp "$job/bin/sha" "$A/$name.sha"; done
(cd "$job/bin" && sha256sum triplelight-import-hdt triplelight wdbench-ids) > "$A/bin.sha256"
(cd "$WORK" && sha256sum wdbench.hdt) > "$A/hdt.sha256"
test "$(cut -d' ' -f1 "$A/hdt.sha256")" = d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f

for stage in build verify; do
  systemd-run --user --scope --quiet -p MemoryMax=12G -p MemorySwapMax=0 \
    env -i PATH="$PATH" RAYON_NUM_THREADS=4 \
    python3 -B "$tool/linux_stage.py" "$stage" "$job/bin" "$WORK/wdbench.hdt" \
    "$job/store" "$job/scratch" "$A/$stage.json" > "$A/$stage.log" 2>&1
done
cp "$job/store/MANIFEST" "$A/"
(cd "$job/store" && sha256sum MANIFEST dictionary.unified spo pso pos osp) > "$A/store.sha256"
python3 -B "$tool/linux_stage_pack.py" "$job/baseline.json.gz" --baseline "$A"
```

The original build and verifier recorded named files only. For new studies
add `--sample-unlinked` to both invocations of the collector. Keep this
choice fixed across compared arms. The hash read warms the input, and
the verification immediately follows the import. Neither stage establishes
a cold-cache latency. If any step fails, retain its directory and logs.
A fresh attempt needs a different directory.

## Export and replay

Run from the repository root with a new output path in a private directory.
The optional sample log is the single `native-feed-v1` JSON record for
100,000,000 sampled SPO rows. Omit that option to make no sample claim.

```sh
tool=bench/vldb/wdbench/linux_stage_pack.py
python3 -B "$tool" "$OUT" --baseline "$A" --sample-log "$SAMPLE_LOG"
python3 -B "$tool" "$OUT" --check --sha256 "$ARCHIVE_DIGEST"
```

Preserve the first command's archive SHA-256 independently. Replay without
an expected digest checks internal consistency only. Export refuses to
overwrite a file. Exit 2 indicates invalid or inconsistent evidence. Exit 0
indicates a valid record, including any measured regressions or documented
fallback. Inspect the printed summary for the outcomes.

For additional arms, use a fresh `$OUT`. Each option accepts one directory.
A single arm also works independently.

```sh
python3 -B "$tool" "$OUT" --baseline "$A" --control "$P" --candidate "$P_SEGMENTS"
```

* `--baseline` is the original six-file build without an ingestion trace.
* `--control` uses the traced importer with `TL_BUILD_TRACE=stages`.
* `--candidate` also requests `TL_CODED_SPO=segments`. Record both
  switches in the actual collector environment. [check_coded_spo.py](check_coded_spo.py)
  checks the importer decision, memory charge and stage spill counters.
  Only `route=used` records actual use. A fallback retains its reason.
* A control and candidate pair must have matching binary and store hashes,
  per-file sizes, dictionary counts, other writer settings and other sort
  runs. The measured spill reduction must match the projection. Deltas use
  reference minus candidate, so negative values represent increases.

## Read the resource measurements

The archive stores observations without a summary. Replay recomputes all
reported peaks, counter deltas, throughput and comparisons. Each stage
retains elapsed sample times and its offset from the first selected build.

| Measure | Interpretation |
|---|---|
| `store.logical_bytes` | Sum of the published file sizes, checked against the final build sample |
| `store.allocated_bytes` | File blocks charged in the final sample, in 512-byte units converted to bytes |
| `sampled_named_peak` | Independent maxima of visible file counts and sizes at the 250 ms polling interval. Temporary files are a subset of the total |
| `sampled_unlinked_peak` | Optional maximum observed through the direct child's open file descriptors under the measured root |
| `sampled_joint_peak` | Maximum of contemporaneous named and unlinked observations, with duplicate device and inode pairs excluded from the unlinked scan |
| `rusage_input_bytes`, `rusage_output_bytes` | Cumulative Linux child block accounting multiplied by 512. These counters do not establish scratch capacity |
| `child_maxrss_bytes` | Peak resident size reported for the child |
| `cgroup.memory_peak_bytes` | Peak of the scoped cgroup, including the monitoring process and charged cache |
| `ingestion.spill` | When traced, successful logical transfers of materialized sort runs below the buffers |

The verifier unlinks its private scratch file immediately and can resize it
between predicates. **Zero named bytes during verification does not establish
zero scratch usage.** Request `--sample-unlinked` on the stage collector
when available. An inaccessible descriptor scan is stored as a missing row.
`unlinked_scans_missed` counts such scans. Both optional peaks are null when
the feature was off or no live scan succeeded. With partial coverage, the
joint peak uses only paired observations. Short-lived files can escape
sampling even with full scan coverage. The tool never estimates a true
scratch peak from writes.

Cgroup CPU and memory event deltas are computed from the original counters.
A memory `max` event is distinct from an OOM kill. The archive keeps numeric
`io.stat` rows when available, without device identifiers. Device layers can
overlap, so replay does not sum those rows.

## Evidence boundaries

The public archive retains the source digest and mapping identity, binary
and store checksums, release revisions, manifest bytes, private stage and log
digests, a hashed boot identifier, a hash of the kernel release, selected
writer switches and numeric observations. It omits absolute timestamps,
private paths, command lines, logs, raw boot and device IDs, host names,
RDF and native rows. The optional native-feed digest covers the decoded
little-endian ID stream. The encoded SPO file has a separate checksum.

Private export checks commands, stage status, matching paths, transcript
markers and the file lists. Public replay can validate their retained
commitments and resource accounting. It cannot regenerate private inputs,
authenticate who ran a process, or independently prove that a checkout
produced a particular binary. Retain the private evidence for those checks.

```sh
cd bench/vldb/wdbench
python3 -B -m unittest test_linux_stage_pack test_linux_stage test_check_coded_spo
```
