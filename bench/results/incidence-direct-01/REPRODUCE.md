# Reproducing the Mac direct build

## Replay the measurements without data, Git or a compiler

In the directory containing this file, run the following commands. Python 3.12 and 3.14 use only their standard libraries. `verify.sh` also requires `shasum` or `sha256sum`.

~~~sh
PYTHON=python3.12 sh verify.sh
python3.14 -IBS -Werror audit.py | cmp - summary.json
~~~

The two SHA-256 anchors are [the failed wrapper attempt](evidence/first-receipt.txt) (`b18b81ba2868e6ccad358a5a981e9f156fc6aab05d48e648bfb6d54dd4f3ae05`) and [the complete run](evidence/final-receipt.txt) (`ac13801f630ab28c0d859faaafbe5dedd90690ec05f33bbcdfc63b41a10c328b`). Each string under `first` and `second` in [observations.json](evidence/observations.json) is the corresponding record's exact ASCII text. The audit hashes it before reading the fields. No program, RDF input, map, dictionary, image, predicate IDs or directory dump is bundled.

The [exporter](archive.py) checks the original small files, including the omitted directory and predicate vector. It verifies the sorted predicate IDs against the directory and projects nine fields per ordinal into a digest. It records the first exception without its path-bearing traceback. An archive holder can rerun `python3.12 -IBS -Werror archive.py "$FIRST" "$SECOND" | cmp - evidence/observations.json`. The first attempt's payload commitments come from its retained manifest. This code never opens the large inputs or outputs.

With `RESULTS` set to the absolute path of the repository's `bench/results`, run `sh verify.sh "$RESULTS"` to check the additional independent references. The script also does this automatically in the normal sibling layout. It verifies the [HDT import](../vldb-wave48/import.json), [V5 inventory](../incidence-billion-01/feed/graph.json), [Linux conversion](../incidence-billion-01/pins.json) and [all 8,604 ordinal rows](../incidence-billion-01/data/whole.csv.gz). The last check compares counts, memberships, bytes, navigation, offsets and lengths, then recomputes the partition plan. The frozen feeder mentions a historical `pins.json` digest beginning `fe633f34` that differs from the published file. This comparison pins the published file separately at `0adc33d67cc4dd6a7e860e064513cf41a2a92078f41349557b0245bb23ddb2f5` and checks the actual dictionary, image and stream identities. Replaying records cannot independently hash an absent graph.

## Rebuild with the exact source inputs

Use an idle arm64 Mac, Bash, Git, `patch`, Rust 1.100.0 with rustup, cached locked Cargo dependencies, and Python 3.12. Run from here. Set `REPO` to a local repository containing [revision 37569c4438](https://github.com/odysa/triplelight/tree/37569c4438a9cfeb98b6551814b034a64def9c1c), `RESULTS` as above, `WORK` to an absent absolute path outside the source tree, and `HDT` to the original immutable [Zenodo 13741626](https://doi.org/10.5281/zenodo.13741626) file. Use a private filesystem with hard links and directory sync. The Mac driver requires more than 42 GiB free at entry after staging.

~~~sh
set -euo pipefail
umask 077
K=$(pwd -P)
PYTHON=python3.12 sh verify.sh "$RESULTS"
PYTHON=python3.12 bash source/rebuild.sh "$REPO" "$RESULTS" "$WORK"
~~~

[Rebuild](source/rebuild.sh) exports the pinned revision into a new directory, applies the [14-file patch](source/combined.diff) and checks [649 build inputs](source/direct-tree.sha256). The recorded combined tree is `a9ed9dae80958cd5e0477e51c5f6b7ed3c686c7c`. It restores `src13` from [history](../incidence-history-01/README.md) and [joins](../incidence-joins-01/README.md), then applies [the segmentation patch](../incidence-segments-01/segment.diff) and checks [all writer sources](source/rect.sha256). The patch was round-tripped on all 14 staged targets. The restored writer matched all 26 source digests. The Mac compilation used `rustc +1.100.0 --edition 2024 -O` for the test and the executable. The original passed 52 writer tests. Cargo built `hdt-pso` and `triplelight-import-hdt` with `--offline --locked --release`, two build jobs and incremental compilation disabled. See the [toolchain](evidence/toolchain.txt) and [original executable and log hashes](evidence/programs.txt). Build paths can change binary hashes. Keep each new manifest independently.

## Run a distinct replication

The [exact Mac driver](source/acquire.py) uses the [sealed helper kit](source/seg-direct-02/SHA256SUMS) for receipt checks, the PSO launcher and digest sink. That kit's own README describes a separate Linux protocol. Its cgroup, eviction and sampling details do not apply to this Mac run. [The first driver](source/first.py) documents the rejected empty-stderr gate.

~~~sh
R="$WORK/run"
(cd "$R/bin" && shasum -a 256 -c SHA256SUMS)
test ! -e "$R/work"
test ! -e "$R/record"
rc=0
python3.12 -IBS -Werror "$K/source/acquire.py" "$R" "$K/source/seg-direct-02" "$HDT" \
  >"$R/build.log" 2>&1 || rc=$?
printf '%s\n' "$rc" > "$R/build.rc"
test "$rc" -eq 0
(cd "$R" && shasum -a 256 build.log build.rc record/* > REPLICATION)
python3.12 -IBS -Werror audit.py --fresh "$R" --references "$RESULTS" > "$WORK/replication.json"
~~~

Keep failures, binaries, outputs, logs and manifests privately. Never retry in the same directory. `--fresh` checks the new plan, binary manifest, full raw directory, independent stream digests and phase receipts. As with the historical run the driver hashes the physical files. Retain the original immutable source throughout. Do not substitute an existing V5 store, dictionary or translated input.
