# Reproduction and privacy

## Offline evidence

Run from the directory containing this file. Standard CPython 3.12 with `gzip` and `lzma` suffices. Keep the published SHA-256 of `SHA256SUMS` separately when transferring this packet.

```sh
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror replay.py --json
python3.12 -IBS -Werror tests.py -v
```

The [offline verifier](replay.py) checks every manifest member. It replays all 22,792 timestamped samples, validates exit and resource accounting, rebuilds the two manifest byte strings and checks the complete digest inventory. It calculates storage and rates from the 1,253,567,798-triple denominator and compares the result against [summary.json](summary.json). The [mutation tests](tests.py) cover swapped identities, altered byte counts, substituted inputs, dropped observations, missing disk usage, failed exits, overlap and resource-control changes.

For the repository check, install this folder as `bench/results/slim-directories-01/billion`. The source lock and patch live in sibling `source`. The baseline precedes this experiment and lives in `bench/results/wd-linux-import-01`.

```sh
python3.12 -IBS -Werror replay.py --installed
```

An external checkout is also supported via `--results "$repo/bench/results"`. That check derives the reference projection from the [pinned Linux baseline](../../wd-linux-import-01/baseline.json.gz) and verifies the mapping ledger, revision 5 patch bytes, source inventory commitments and CLI identity. Follow the [source checks](../source/README.md) to verify the Git tree against the commit objects. Follow the [reference instructions](../../wd-linux-import-01/README.md) to replay the historical timings from their own raw observations.

## Acquisition rerun

These optional steps require the large original input and native binaries. Keep all resulting logs private. The released [collector](collector/slimhdt.py), [streaming decoder](collector/recover.py) and [acquisition replay](collector/replay.py) are byte-identical to the measured versions. Their private receipts deliberately retain paths and host details. The small public verifier above runs neither engine.

1. Use a fresh working directory on a private disk. Prepare a full checkout from the patch in the [source guide](../source/README.md). The base is `4e5f3b3b7d0338440f83c8d9bd400ecc7e965207` and the full patched tree is `d74c78d516f90e11102ec51a62f9bb2f9a1221f3`. The term *revision 5* identifies this candidate patch. *V5* identifies the historical `RDFIDX05` file layout.
2. Stage the trusted [Zenodo HDT](https://doi.org/10.5281/zenodo.13741626), 13,455,782,866 bytes with SHA-256 `d50ad102d83d0203e7e1b65998b91a37dbf04fa713db458d68945798bb15751f`. Use only this benchmark format. The importer checks the digest on its opened input and applies the [derived-55-v1 mapping](../../../vldb/wdbench/variant.json). Use a separate immutable input. Keep existing snapshots untouched.
3. Build locally with the release locks. The examples assume Bash. Set `TREE` to the revision 5 checkout, `WORK` to an empty scratch parent and `HDT` to the input file. Use absolute paths. Set `KIT` while in this packet directory.

```bash
set -euo pipefail
umask 077
KIT="$(pwd -P)/collector"
BIN="$WORK/target/release"
(
    cd "$TREE"
    cargo +1.100.0 build --locked --release --manifest-path bench/vldb/hdt/Cargo.toml \
        --target-dir "$WORK/target"
    cargo +1.100.0 build --locked --release --features server --bin triplelight \
        --target-dir "$WORK/target"
)
IMPORT="$BIN/triplelight-import-hdt"
CLI="$BIN/triplelight"
IMPORT_SHA=$(sha256sum "$IMPORT" | cut -d' ' -f1)
CLI_SHA=$(sha256sum "$CLI" | cut -d' ' -f1)
BOOT_SHA=$(sha256sum /proc/sys/kernel/random/boot_id | cut -d' ' -f1)
ROOT="$WORK/acquisition"
mkdir "$ROOT"
```

The measured binary hashes are in [run.json](receipts/run.json). Local paths and toolchain differences can change binary bytes. Record the new digests and treat each fresh acquisition as a separate experiment. A digest confirms file identity, with compilation provenance checked separately.

Use an otherwise idle x86-64 Linux machine with eight visible CPUs. The measured collector used CPython 3.12.3, Linux 6.8, four Rayon threads, one permutation worker and no CPU bandwidth quota. Run each native process in a fresh cgroup v2 scope with 12 GiB memory and zero swap. The driver checks these constraints and inherits the scope. The example below requires user-level systemd scope delegation. An equivalent supervised scope is sufficient.

Allow at least 65,127,159,838 free bytes after staging and before import, and 23,632,748,168 free before verification. These preflight values use a 12-byte raw record, two raw generations plus the reference image for build, one additional generation for verification and a separate 8 GiB reserve. The 50 ms guard can terminate the native process group on a reserve breach. Variable-width terms, sampling gaps or unrelated writes can defeat a capacity estimate. Leave additional headroom.

```bash
set -o noclobber
record_hdt_scope() {
    local label="$1"
    local status=0
    shift
    systemd-run --user --scope --quiet --property=MemoryMax=12G \
        --property=MemorySwapMax=0 "$@" > "$ROOT/$label.out" 2> "$ROOT/$label.err" || status=$?
    printf '%s\n' "$status" > "$ROOT/$label.rc"
    return "$status"
}

record_hdt_scope build python3.12 -IBS -Werror "$KIT/slimhdt.py" build \
    --binary "$IMPORT" --binary-sha256 "$IMPORT_SHA" --boot-sha256 "$BOOT_SHA" \
    --require-12g --hdt "$HDT" --output "$ROOT/build" --mode offsets \
    --sample-ms 100 --timeout-s 10800

record_hdt_scope verify python3.12 -IBS -Werror "$KIT/slimhdt.py" verify \
    --binary "$CLI" --binary-sha256 "$CLI_SHA" --boot-sha256 "$BOOT_SHA" \
    --require-12g --trial "$ROOT/build" --output "$ROOT/verify" \
    --sample-ms 100 --timeout-s 7200

record_hdt_scope recovery python3.12 -IBS -Werror "$KIT/recover.py" \
    "$ROOT/build/work/snapshot" --mode offsets
python3.12 -IBS -Werror "$KIT/replay.py" "$ROOT/build" "$ROOT/verify" \
    "$ROOT/recovery.out" > "$ROOT/replay.json"
sha256sum "$ROOT/build/result.json" "$ROOT/verify/result.json" \
    "$ROOT/recovery.out" "$ROOT/replay.json" > "$ROOT/EVIDENCE.sha256"
```

The driver sets `TL_SLIM_V5=offsets` for the importer. Native verification uses a 128 MiB cache target and no writer flag. The optional range-reuse query switch is absent. Keep the default input policy, which skips a second prehash. Do not run stages concurrently. A build exit of zero only establishes `built_pending_verification`. Require native verification, successful reconstruction and a successful acquisition replay. Preserve every failure or partial image, including the supervisor exit if a collector itself dies. Use a new directory and register separate attempts before retrying.

## How the public files were made

The [normalizer](normalize.py) checks the restored archive digest and three underlying source manifests, all 55 extracted files, stage registrations and release binary identities. It invokes the original acquisition replay offline and requires agreement with the archived result. It reads only pinned handoff contents and outputs no raw logs.

- [run.json](receipts/run.json) retains allowlisted launch settings, stage status, child and cgroup resource counters, guards, sampling coverage, source commitments and the interval from build start to verification end. The first spawn is time zero. Absolute clocks, process IDs, host and boot identifiers, cgroup names, absolute paths, device metadata and environment values unrelated to the experiment are omitted. The all-stage boot comparison survives as a boolean.
- [The reconstruction](receipts/reconstruction.json) preserves member sizes, footer identities, digests, layout and witness counts. File modification timestamps are removed after verifying stability across the three phases. [The baseline projection](receipts/reference.json) retains the old manifest, sizes, digests and limited historical resource context.
- The original [build](receipts/build.samples.jsonl.xz) and [verification](receipts/verify.samples.jsonl.xz) streams contain only relative clocks, numeric counters, observation flags and fixed file categories. The normalizer validates the schema before lossless XZ compression. Replay checks the exact expanded SHA-256 for each stream. Only the three-line [import diagnostic](receipts/import.txt), [verification inventory](receipts/verify.txt) and [registered protocol](receipts/protocol.md) accompany those measurements.
- The [previous incomplete attempt](collector/archive.json) records an earlier, separate collection failure. Run `python3.12 -IBS -Werror collector/archive_check.py "$repo"` against a checkout with the archived controls to recheck its source receipts.

Custodians with both the original archive and its restored directories can run the following read-only audit. The private root needs the original `results331-private.tar.gz`, the directories `wdcompact330`, `wdverify330` and `wdrecover330` and the matching sibling `.sha` files. This optional audit accepts the pinned run only. New acquisitions use the collector replay.

```bash
python3.12 -IBS -Werror normalize.py "$PRIVATE_ROOT" \
    --baseline "$repo/bench/results/wd-linux-import-01/baseline.json.gz" \
    --source "$repo/bench/results/slim-directories-01/source"
```

## Resource definitions

Wall time spans spawn through `wait4`. Child CPU is user plus system time. Cgroup CPU is the delta in `cpu.stat usage_usec` converted to seconds, including the observer. Linux `ru_maxrss` is multiplied by 1,024. The sampled process RSS uses `VmRSS`. Kernel input/output block counts are multiplied by 512 and describe cumulative accounting.

Each work-area scan counts recognized output, other named files and same-device regular files with no remaining link visible via the child’s file descriptors, deduplicated by device and inode. Logical and allocated sizes use `st_size` and `512 × st_blocks`. Scratch combines named temporary and observed unlinked bytes. Total adds concurrent output. Observed time gaps include the start and end of each stage. The safety guard polls separately.

The optional term-volume model in `run.json` is an inference. During staging, 824 distinct dictionary lengths coincided with a stable sorted-run total of 18,854,808,965 bytes. Assuming 14 bytes of run overhead per 364,803,889 source codes gives 13,747,554,519 bytes of term text. The conditional 56,537,225,246-byte planning envelope is distinct from the measured 56,063,728,386-byte logical peak.
