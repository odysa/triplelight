# Slim directory source and reproducibility checks

The two measured patches preserve the V5 frame payload and change the frame directory. The historical prototype and revision 5 produced the same image inventories. **The storage result replicated. Query timing was mixed.** The earlier prototype also failed structural checks. Use the [development record](history/README.md) to distinguish measured sources from regression controls.

## Verify without building

Install this directory as `source/` beside `historical/` and `revision5/`. Run the following commands from the directory containing those three folders. A local Git clone containing #783 and #784 and CPython 3.12 with its standard library suffice. Set `repo` to the full clone if the evidence is outside the repository.

```bash
set -euo pipefail
repo=$(git rev-parse --show-toplevel)
python3.12 -IBS -Werror source/verify.py --repository "$repo" --release .
python3.12 -IBS -Werror source/tests.py -v
python3.12 -IBS -Werror verify.py
```

The [source verifier](verify.py) reads committed objects directly. It reconstructs the full patched Git trees in memory, verifies the [17 file transitions](changes.tsv) and regenerates the original three source inventories. It checks five additional development snapshots, including a version that changes only the tests and exposes three failures. It streams both synthetic graphs, checks every repeated-fence rank interval against the stream and compares predicted directory lengths with both campaigns. The parent verifier separately replays the reported measurements.

If the repository is unavailable, `source/verify.py --receipts-only --release .` skips Git reconstruction. For a detached kit, replace `--release .` with `--jena DIR` pointing to the [pinned standalone Jena package](../historical/jena/README.md). This verifies the same two graph streams and typed results independently of the two campaign folders. The public source packet contains no binaries, graph copies, host logs or new timing data.

## Exact revisions

| Revision | Base commit | Full patched Git tree |
|---|---|---|
| [Historical](historical.patch.gz) | `799baa1f914c002aadba277f1fc5f6147225a443` (#783) | `8c6a6d67d5c64e2cf14d7af27fdde13eae74d68d` |
| [Revision 5](revision5.patch.gz) | `4e5f3b3b7d0338440f83c8d9bd400ecc7e965207` (#784) | `d74c78d516f90e11102ec51a62f9bb2f9a1221f3` |

The historical diff expands to 44,614 bytes, SHA-256 `bbcd2f81f83df44d3d923d57d46c78c01785959a920ac0509cd865b5c9613e2e`. Revision 5 expands to 74,500 bytes, SHA-256 `72c9a01a758120be09409cd45fb9e5398b5087a7cf6a4cfb326f4b759d4aa04a`. The [lock file](sources.json) distinguishes full Git trees, build source inventories, binary digests and the two evidence manifests. Both bases give byte-identical clean build selections. The measured clean binaries were shared. Prototype and revision 5 candidate binaries differed.

The following export reconstructs only the files in a build selection. Use `clean`, `historical` or `revision5`. Each export requires a new directory. The clean and historical lists have 722 and 724 files. Revision 5 has 738, including 13 HDT helper files. Its complete diff additionally updates one documentation link outside the staged selection. The recorded SHA-256 source manifests use lowercase SHA-256, two spaces, bytewise sorted relative names and LF. Revision 5 prefixes each name with `./`.

```bash
umask 077
work=$(mktemp -d)
work=$(cd "$work" && pwd -P)
python3.12 -IBS -Werror source/verify.py --repository "$repo" --release . \
    --export revision5 "$work/staged"
```

For a fresh, fully patched checkout and optional native checks, use this separate path. Provide Rust 1.100.0, locked dependencies locally, `deslop-please` 0.1.3 and `rust-analyzer`. The measured platform used Rust and Cargo 1.100.0 on x86-64 Linux. A compatible build can produce different binary bytes. The archived release hashes identify measured executables but cannot prove compilation provenance.

```bash
git clone --local --no-checkout "$repo" "$work/tree"
git -C "$work/tree" checkout --detach 4e5f3b3b7d0338440f83c8d9bd400ecc7e965207
gzip -dc source/revision5.patch.gz > "$work/revision5.diff"
git -C "$work/tree" apply --index "$work/revision5.diff"
test "$(git -C "$work/tree" write-tree)" = d74c78d516f90e11102ec51a62f9bb2f9a1221f3
(
    cd "$work/tree"
    export CARGO_NET_OFFLINE=true
    ci/deslop.sh
    cargo +1.100.0 test --locked -p triplelight-storage --lib
    cargo +1.100.0 build --locked --release --features server --bin triplelight --example embedded_bench
)
```

Inspect the [historical methods](../historical/METHODS.md) and [revision 5 methods](../revision5/METHODS.md) before interpreting build or query runs. Keep each candidate snapshot separate from production and older readers. These opt-in magics require compatible readers.

## Independent graph and answer reference

The two bundled `jena/` folders have the same manifest. The verifier reuses one copy and checks the other. It recreates 36,109 and 1,000,717 triples, all query and answer texts and the exact 32 ordered reference results, with 59 solution rows across the two graphs. Only the full graph entered the campaigns. The reference uses strict N-Triples parsing, the SPARQL 1.1 parser and exact ordered comparison of URI and typed integer terms. The launcher uses standard ARQ query execution. It does not set global ARQ strict mode.

To rerun Jena, start with JDK 21 in `JAVA_HOME` and the 39 pinned local Maven jars. Both input graphs together require 53,200,084 bytes. The existing [Jena instructions](../historical/jena/README.md) describe checksums, replay options and retained failures.

```bash
(
    cd historical/jena
    mkdir "$work/data"
    for scale in small full; do
        python3.12 -IBS -Werror panel.py generate "$scale" "$work/data/$scale"
    done
    python3.12 -IBS -Werror run.py "$work/data" "$work/attempt" \
        --jdk-home "$JAVA_HOME" --repository "$HOME/.m2/repository"
    python3.12 -IBS -Werror grade.py "$work/attempt/receipts"
)
```

## What the byte model explains

A frame holds up to 256 rows. A stock V5 directory uses 36 bytes per frame. For the compact dictionary domain, one fence term fits in 32 bits with three tag bits and 29 ordinal bits. The literal layout stores three such terms, a four-byte checksum and one width byte. A partial last frame also needs two length bytes. At 3,910 frames per order, the four literal directories save `4 × (19 × 3,910 − 2) = 297,152` bytes.

When successive POS fences share a predicate and object, the next entry can omit their eight bytes. The 3,001 repeats save 24,008 more. Two one-byte counters per maximal repeated run cost 496 bytes for 248 runs. Net savings reach **320,664 logical bytes**. Offset metadata makes the repeat image larger and enables an optional rank shortcut. This accounting excludes in-memory expansion. It does not predict timing.

For equal fence pairs in the half-open frame interval `[L,U)`, sortedness forces every intervening frame to contain only the pair. Let `tail` be the matching suffix length of frame L minus one, and `head` the continuation length in frame U. For two or more equal fences the posting starts at `256 × (L + 1) − 1 − tail` and ends before `256 × U + head`, or at the row count at EOF. Both counters fit in one byte. One frame may end a posting and start another.

[ranks.py](ranks.py) counts real postings from the fixture stream and reconstructs the 13 small and 248 full repeated-run intervals from frame boundaries. [The tests](tests.py) cover all 65,536 counter combinations, adjacent and final runs, invalid counters, source context, renames and receipt mutations. These are offline model checks. The recorded 495 endpoint decodes come from directory validation. The campaigns have no query-path counter proving that range reuse activated.
