# Reconstruct the path-union experiments

A selector can recur across trials while its executable changes. For example, the span search in the routing study ran inside a different executable from the span search in the earlier nine-arm study. To recover a treatment, choose the **study's revision first**, then its selector.

| Revision | Cumulative patch prefix | Edits + additions | Pinned files | Study and assigned arms |
|---|---|---:|---:|---|
| `stock` | none | 0 + 0 | 632 | S in every comparison |
| `real` | `2ca841ad481a` | 2 + 2 | 634 | Synthetic pilot, strict rerun and mapped-graph trial, S U P C |
| `adaptive` | `05573452ced3` | 10 + 4 | 636 | One-pass experiment, S U P C B A |
| `span` | `4a169fe62d84` | 10 + 8 | 640 | Compressed candidates, S U P C B A L I T |
| `route` | `f8112c6ccbf7` | 10 + 9 | 641 | Main and adversarial routing panels, S U I T R V |
| `sparse` | `4f31daf7f354` | 10 + 10 | 642 | Bound input kit, S U I T V K |

The original two synthetic registrations shared both executable pairs. The mapped-graph study used the same source overlay with separate Linux builds. The two routing registrations also shared both pairs. The four synthetic releases with program receipts reused the same stock pair. The sparse entry identifies a source revision and a bound kit only.

S uses the stock executable. U uses the treatment executable with `TL_PATH_UNION` absent. Set that variable in a **fresh process** for P `packed`, C `compact`, B `single`, A `adaptive`, L `plain`, I `bits`, T `span`, R `route`, V `survey` or K `sparse`. The policy is cached within a process. The assigned arms above can be a subset of the compiled options. Leave `TL_PATH_UNION_TRACE` unset for timings. None of these experiments warrants changing the default.

## Offline checks

From a checkout with the exact [20 integrated files](final.sha256), run the commands below with CPython 3.12 or 3.14. The shallow check uses the standard library and reads only the listed files outside this packet. It requires neither Git history nor a compiler.

```sh
ROOT="$PWD"
KIT="$ROOT/bench/results/path-union-source-01"
python3.12 -IBS -Werror "$KIT/verify.py" --final "$ROOT"
python3.12 -IBS -Werror "$KIT/test_verify.py" --final "$ROOT"
```

The check reconstructs all five exact cumulative diffs and matches their full SHA-256 digests in [sources.json](sources.json). It reverses the sparse diff to recover ten original files and remove ten additions. Each diff then runs independently, forward and back, on that recovered stock. The verifier checks hunk positions and context, Git blob prefixes, file modes in the diffs, all changed-file manifests and the selector spellings. It rejects drift, including later edits to a pinned file. This mode leaves the other 622 base files unchecked.

The [13,440-byte archive](revisions.xz) represents 561,331 bytes of original diffs. The [codec](overlay.py) sorts the unique byte lines of the 20 integrated files. It appends 166 missing lines including historical text and file headers. Integer tokens select a line and one of three diff prefixes. Strings carry metadata. Re-encoding must reproduce the decompressed JSON exactly. The archive contains project changes only and requires no executable deserializer.

## Recreate a build directory

Use a full local clone as `HISTORY`. It may also be `ROOT`. The verifier invokes only `git ls-tree` and `git cat-file`, disables lazy fetching and reads both commits without changing any checkout. `--out` must name a new directory under an existing parent. Run once per desired revision.

```sh
HISTORY="$ROOT"
WORK="$(mktemp -d)"
for REV in stock span route; do
    python3.12 -IBS -Werror "$KIT/verify.py" --final "$ROOT" \
        --history "$HISTORY" --variant "$REV" --out "$WORK/$REV" || exit 1
    (cd "$WORK/$REV/tree" && shasum -a 256 -c ../inputs.sha256) || exit 1
done
```

For a read-only check omit `--variant` and `--out`. The baseline is `c70db09a0247c7dffbc7c144d10b157cda04bc6e`. The span and route build records name `56228c321436fb82d59cb467b9b6cee4ba511db8`. Both revisions must agree in all selected path names, Git modes and blob IDs. The [selected roots](history.py) cover both Cargo projects, their locks, the local crates and vendor tree, examples and supporting files. The verifier hashes all 632 selected file contents and each rebuilt inventory. No equivalence claim extends to unrelated repository paths.

Each result has a `tree/` and a sorted `inputs.sha256` inventory. Treatments also include `treatment.diff` and `SOURCE.sha256` covering the changed files only. For `real` that four-file inventory differs in scope from the old synthetic kit's 16-file focus list, which omitted the new tests. A full check with the original packet verifies all 16 paths. The shallow check verifies the three overlapping source files.

To make comparable fresh executables, preinstall Rust 1.100.0 and cache both locked dependency sets. For example, after the exports above, use unique target directories for each revision.

```sh
export RUSTUP_TOOLCHAIN=1.100.0 CARGO_BUILD_JOBS=3 CARGO_INCREMENTAL=0
for REV in stock span route; do
    export CARGO_TARGET_DIR="$WORK/$REV/target"
    (
        cd "$WORK/$REV/tree" &&
        cargo build --offline --locked --release --features server --bin triplelight &&
        cargo build --offline --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
    ) || exit 1
done
```

The executables appear in `$WORK/$REV/target/release/`. Use the corresponding acquisition controller to freeze fresh registrations. This is a build recipe. The source verifier never compiles code or runs a query.

## Cross-check archived records

[builds.json](builds.json) records selected roles, executable SHA-256 values and registration pins. The Linux release commitment is the build-receipt inventory. Each macOS release commitment is the original release manifest. The published span and route registrations have separate digests because redaction changed their bytes.

Add one or more `--bind NAME=DIRECTORY` options to the verifier. Each option checks the indicated packet without importing its code. These checks cover the common fields and complement each packet's own replay.

| Name | Directory supplied | Checks |
|---|---|---|
| `original` | Four-arm synthetic result root | Pilot and strict registration, kit, source focus and executable pairs |
| `real` | Mapped-graph result's `source/` directory | Base archive, patch, inventories, build receipts, executable pairs and observation pin |
| `adaptive` | Six-arm adaptive result root | Source, registration and executable pairs |
| `span` | Nine-arm span result root | Patch, source, published assignment and executable pairs |
| `route` | Routing result root | Same checks for both matrices |
| `sparse` | Bound six-arm sparse kit directory | Kit seal, patch and source |

Program digests identify recorded binaries. They cannot prove which compiler, environment or source produced them. Matching the selected source bytes does not promise byte-identical new executables, reproduce a dataset, verify answers or establish timing equivalence. Keep new observations separate from the archived runs.
