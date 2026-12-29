# Which ranks can still change a positive return?

These are the exact source variants for two synthetic studies, [G versus H and G versus E](../path-union-age-01/).
They share an archived G build. H and E were tested in separate campaigns.
All three use `TL_PATH_UNION=sparse` at process startup in **different executables**.
The selector is opt-in. A source change or a reduction in seeks alone cannot establish a latency benefit.

```text
stock 56228c321436fb82d59cb467b9b6cee4ba511db8
    └── K ── G   Gabow root candidates and sparse active slots
             ├── H   scan a short prefix
             ├── E1  failed structural gate ── layout repair ──┐
             └── E   active-age index ◀────────────────────────┘
```

| Source | Cumulative SHA-256 prefix | Changes from G | Local cycle / backend tests |
|---|---|---|---|
| [G](../path-union-gabow-source-01/) | `b83a972320ba` | reference | 46 / 2 passed |
| H | `51745395c6e4` | `sparse.rs` | 49 / 2 passed |
| E1 | `ec2667e3104f` | `fresh.rs`, `sparse.rs` | stopped before tests |
| E | `c5a3e7d8d5d2` | `fresh.rs`, `sparse.rs` | 50 / 2 passed |

## What changed

When the top component root occupies active slot `c`, a probe can discover a fresh rank,
merge with an active slot before `c` or establish a singleton loop. Returned siblings may
remain active. A seek can overshoot, so the actual hit still needs checking.

* G already skips visited ranks once no earlier component exists.
* H also uses the minimum qualifying **rank** among older active slots for `c ≤ 8`.
  Slot order differs from rank order. Beyond the cutoff H skips closed negatives and
  can still probe quadratically many earlier siblings.
* E keeps the oldest active slot in each group of 64 ranks. It reuses the upper
  survivor bitmap words for subtree minima during search and rebuilds the masks
  before enumeration. This removes the cutoff but adds maintenance and lookup work.

**E1 never ran a trial.** Formatting and Clippy passed. The local structural CI check
exited 1 with [five accesses to `Fresh::words`](failure.txt) from `Buckets`.
In E1, `Buckets` reached inside a `Fresh` whose upper words temporarily meant ages.
The repair gives `Buckets` ownership of its own words until `finish` restores the
bitmap invariant and returns a `Fresh`. The traversal file stayed byte-identical.
The revised gate exited 0 with one known finding left. Replay preserves the original
diagnostic, checks all five source lines and requires the repaired tree to equal the
direct G-to-E patch in both directions.

## Offline replay

Run from this directory with CPython 3.12 or 3.14. No compiler or workload is required.
The verifier authenticates the [G bridge](../path-union-gabow-source-01/), which reads
the frozen [source dictionary](../path-union-source-01/) and
[integration snapshot](../path-union-wd-01/). Use `--results DIR` for another
directory containing those three siblings.

```sh
PYTHON=python3.12 sh verify.sh
out=$(mktemp -d)
python3.12 -IBS -Werror verify.py --patches "$out/patches"
```

This checks forward and reverse patches, Git blob prefixes, 20 changed files and
642 selected input hashes per source. The export contains `G.diff`, `H.diff`,
`E1.diff` and `E.diff` against stock, their `.sha256` overlay manifests, four
relative patches and an inventory. Use `G-to-H.diff` and `G-to-E.diff` with
the [trial kits](../path-union-age-trial-01/). Export destinations must be new.

A full clone containing the two commits from the source dictionary enables checks
of all input bodies and both Cargo locks. Git is read-only with lazy fetching disabled.
The following commands also illustrate a fresh build using preinstalled Rust 1.100.0
and cached dependencies. Run from a full checkout, keeping `out` from above.

```sh
root=$(git rev-parse --show-toplevel)
PYTHON=python3.14 sh verify.sh --history "$root"
export RUSTUP_TOOLCHAIN=1.100.0 CARGO_BUILD_JOBS=3 CARGO_INCREMENTAL=0 CARGO_NET_OFFLINE=true
for v in G H E; do
    python3.12 -IBS -Werror verify.py --history "$root" --variant "$v" --out "$out/$v" || exit 1
    (
        set -e
        cd "$out/$v/tree"
        export CARGO_TARGET_DIR="$out/$v/target"
        cargo test --offline --locked -p triplelight-exec path::cycles::
        cargo test --offline --locked -p triplelight-storage try_probe
        cargo build --offline --locked --release --bin triplelight
        cargo build --offline --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
    ) || exit 1
done
```

`--variant E1` exports the rejected tree for inspection. Exports contain the selected
build inputs, so repository CI scripts require a disposable full checkout at the pinned
stock revision with the corresponding cumulative patch applied.

## Evidence boundary

[Full pins and recorded build settings](identity.json) bind the separate registrations,
profile manifests, captures, release receipts and six executable hashes. Replay verifies
the receipt inventories, exit-code commitments, shared G release and acquisition digests.
The test counts and compiler settings are transcribed from the archived logs. Original
logs, absolute paths and executables remain private except for the structural diagnostic.
`python3.12 -IBS -Werror verify.py --binaries DIR` additionally hashes local archived
`DIR/{G,H,E}/{wdbench-ids,triplelight}` without executing them. A fresh build may
differ bytewise. These checks establish source identity and consistency of the recorded
bindings. They cannot attest how an executable was built or replace answer validation.
