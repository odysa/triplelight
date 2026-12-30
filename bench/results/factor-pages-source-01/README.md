# Reconstructing the factorized page engines

The paging studies span three public commits and four experimental source trees. A strategy name such as `rank` does not identify an executable. This kit reconstructs the exact inputs for each build from local Git history and four incremental patches. It contains no graph, timed results or executable programs from the measurements.

## Which engine ran?

| Acquisition | Control build | Trial build | Scope |
|---|---|---|---|
| macOS, five arms | `mac-stock` | `candidate` | Pilot and synthetic small, stress and trillion panels |
| Linux, five-arm pilot | `base` | `candidate` | Three cases, diagnostics only |
| Linux, seven arms | `base` | `profile` | Thirteen bounded pages on V5 |
| Linux, ten-arm pilot | Within `duo` | `duo` | Three cases, diagnostics only |
| Linux, ten arms | Within `duo` | `duo` | Thirteen bounded pages across V5 and SEG1 |

Both Linux pilots had 18 memory refusals each. Each thirteen-page acquisition had 78 diagnostic refusals and 624 unissued timed calls. All four Linux acquisitions closed with status 2 for incomplete coverage. A successful source reconstruction leaves those outcomes unchanged.

[Build receipts](builds.json) bind each acquisition to the SHA-256 of its HTTP server, ID worker and owned-value worker. The macOS and Linux pilots use identical candidate source and different platform binaries. The two ten-arm runs share a single binary set. The later `safe725` build was registered separately for the unmodified workload. None of the page measurements used it.

For the five- and seven-arm experiments, `stock` uses the control executable. All other arms use the corresponding trial executable. Unset `TL_FACTOR_PAGE` for `stock` and `off`. Set it to `1` for `on`, or to the arm name for `rank`, `adaptive`, `profile` and `suffix` where listed. Leave `TL_SEGMENT_STORE` unset.

The ten-arm comparison uses V5 for `off`, `rank`, `profile` and `suffix`. For each `inc_` arm, open SEG1 with `TL_SEGMENT_STORE=1` and use the same page setting after removing the prefix. The two additional arms select `weighted` for `inc_weighted` and `weighted-sparse` for `inc_sparse`. These settings request a policy. Actual execution can fall back.

## Source differences

[Source identities](sources.json) record full upstream commits, complete staged tree IDs, patch digests, file counts and original export commitments. The three upstream trees have identical bytes for all 1,064 stock build inputs. Their full Git identities differ.

| Version | Public parent commit | Change from the preceding experimental stage |
|---|---|---|
| `mac-stock` | `e2bd37c96d01721388d3878f0d349fba43295bdf` | Original macOS stock tree |
| `base` | `37569c4438a9cfeb98b6551814b034a64def9c1c` | Original Linux stock tree |
| `candidate` | Same as `base` | [12 paths](patches/candidate.diff) add slice fusion, scan paging, V5 rank reads and adaptive merging |
| `profile` | Same as `base` | [6 paths](patches/profile.diff) add degree reuse and certified suffix restarts |
| `duo` | Same as `base` | [26 paths](patches/duo.diff) integrate SEG1, weighted and sparse access, workspace guards and executor changes |
| `safe725` | `74338c8435d86e72466a4c737138c2662dc22a76` | [17 paths](patches/safe725.diff) harden cancellation, cold-frame loading and read-only directory handling |

Each row uses its own parent plus the ordered patch list in the catalog. The final row reapplies the earlier deltas to its newer parent. Holding the executable fixed and switching the policy isolates a different question from comparing builds.

## Verify and reconstruct

Use a POSIX shell, Python 3.12 or 3.14, Git 2.31 or later and `sha256sum` or `shasum`. Start in this directory. Set `REPO` to an absolute path to a local TripleLight checkout containing the listed commits and `WORK` to a writable directory outside the kit. Each destination must be new. No history is fetched.

```sh
set -eu
umask 077
export PYTHON=python3.12
sh verify.sh
sh verify.sh "$REPO"
VERSION=profile
OUT="$WORK/$VERSION"
"$PYTHON" -IBS -Werror restore.py "$REPO" "$VERSION" "$OUT"
```

The first command checks the kit, patch structure, build mappings and rejection tests even on a shallow checkout. The second reconstructs all six versions in turn. A single-version export requires only its parent and associated Git objects.

[The reconstruction](restore.py) reads the pinned parent into a private index, applies zero-context patches with whitespace errors rejected and verifies the complete Git tree. It materializes the ten original build roots under `$OUT/src`, hashes every file in sorted order and verifies the manifest. The Linux exports also reproduce each original revision and two-line seal. The base revision was a commit ID. The experimental revisions were staged tree IDs. The macOS stock export uses the same build-input manifest as the Linux base.

For the macOS measurement helper, add `--staged` to retain the checked Git index. Use `$OUT/src` and the full `tree` value from the catalog for the helper's source and `--tree`. The local index marks omitted paths as skipped and borrows objects from `REPO`. Keep that checkout available. The final CLI regression test belongs to the full `safe725` tree, outside the historical Linux export.

## Rebuild locally

Preload Rust 1.100.0 and both locked dependency sets. The recorded targets were `aarch64-apple-darwin` and `x86_64-unknown-linux-gnu`. Continue from the previous commands, keeping outputs separate for each version.

```sh
(
    cd "$OUT/src"
    unset RUSTFLAGS CARGO_ENCODED_RUSTFLAGS
    export CARGO_TARGET_DIR="$OUT/target" CARGO_BUILD_JOBS=2 CARGO_INCREMENTAL=0
    case "$VERSION" in
        duo|safe725) extra=,incidence ;;
        *) extra= ;;
    esac
    cargo +1.100.0 build --offline --locked --release \
        --features "server$extra" --bin triplelight
    cargo +1.100.0 build --offline --locked --release \
        --manifest-path bench/vldb/wdbench/Cargo.toml --features "owned$extra" \
        --bin wdbench-ids --bin wdbench-owned
)
```

Record new hashes for all three programs in `$OUT/target/release`. The original executable digests identify measured programs. Reconstructed source alone cannot guarantee byte-identical linking on another host.
