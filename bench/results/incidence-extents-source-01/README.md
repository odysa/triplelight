# Rebuild the six physical RDF index extents

This source companion to [the extents study](../incidence-extents-01/README.md) reproduces the acquisition and its controls. It ships no executable, graph, dictionary, index, lockfile or machine log. The **tiny** profile generates its own synthetic inputs. The **all** profile needs an authorized copy of the exact registered image. The [public proof](../incidence-extents-01/README.md) can be checked independently without either.

## Frozen inputs

The historical engine tree was `f66d94b776e7a7eafb3d0378937b55c7bc9204b4`, the tree of public squash #810 (`b6e70edbc65fe2f079dcc527220ddb5407095f00`). Reproduction uses public #811, commit `1a9cd0b158a0b0382cad68015453cb54fe16a257`, tree `05532428a7784a589dce15c719c1dff4d002b24a`. The two revisions have identical engine sources, Cargo inputs, vendor tree and WDBench package. The changes between them are in documentation, CI and result packets. [The historical source list](source/source-sha256.json) constrains the format-sensitive files again at staging. A newer checkout can supply the Git objects and matching evidence without becoming the measured engine.

| Input | Historical SHA-256 |
|---|---|
| [Acquisition inventory](historical.sha256) | `cc24d155494bba2a786c3697d8245b62b8fc5869f32db3fed11a097987af14b4` |
| [Rust worker](source/six969.rs) | `b2fadb4d927bfc58b16f1890309b824f821e17811ed606bb773a51f4446cb217` |
| [Controller](source/control.py.in), after restoration | `5e02c299d5a5d119d2403d80072659324f9c2d19f5bbf9285c8063766179054e` |
| [Input commitments](source/anchors.json) | `00eb9c403712df38e7b061c012cd86541b866ac1333eb3001cf7b35208b5418e` |

`SHA256SUMS` covers this public source kit. `historical.sha256` records the earlier acquisition inventory, including the digest of the superseded README and the exact fixture hashes. The original README is omitted. [prepare.py](prepare.py) restores the original program names and appends exactly one LF to each `.py.in` template to recover its historical trailing blank line. Every program must reproduce the original digest before execution. To inspect these sources alone, use `python3 -IBS -Werror prepare.py restore NEW_DIRECTORY` from this directory.

## Checks without a build

Run from the repository root. Use Python 3.12 or 3.14, a POSIX shell and `sha256sum` or `shasum`. Set `ROOT` to the absolute repository root and `WORK` to a fresh directory outside the repository whose parent already exists. The shell examples assume the same variables throughout.

```sh
set -eu
umask 077
ROOT=$(pwd -P)
RESULTS="$ROOT/bench/results"
TOOLS="$RESULTS/incidence-extent-tools-01"
PROOF="$RESULTS/incidence-extents-01"
PYTHON=python3.12 sh "$TOOLS/verify.sh"
PYTHON=python3.14 sh "$TOOLS/verify.sh" --history "$RESULTS"
PYTHON=python3.14 sh "$PROOF/verify.sh" --history "$RESULTS"
```

The first command checks the kit, restored programs, schedules and input commitments. The history check verifies seven public input files by SHA-256, regenerates the [synthetic source](../incidence-semantics-01/fixture.py) and [independent SEG bytes](../incidence-semantics-01/wire.py), and checks all six tiny ID stream digests. It checks the registered full-graph commitments from small receipts. Only the native run below performs new physical writes and readbacks.

## Native synthetic control

Use 64-bit macOS or Linux with Git history containing #811, Rust 1.100.0 via rustup, and the cached dependencies for the frozen `bench/vldb/wdbench/Cargo.lock`. The build is offline. A shallow checkout missing that historical commit cannot build this profile.

```sh
: "$WORK"
PYTHON=python3.12 sh "$TOOLS/native.sh" "$ROOT" "$WORK"
```

The script exports only the selected #811 paths via `git archive` into `WORK/engine`. It creates `WORK/acquisition` for the exact acquisition programs, `WORK/build` for the standalone WDBench example and `WORK/target` for compilation. The historical [stager](source/stage.py.in) copies the frozen lockfile, points the manifest at the isolated engine and records the staged inputs in `build/STAGE.json`. The worker is tested and built in release mode with `--offline --locked --example six969 --features incidence,spool`. [native.sh](native.sh) contains the full commands. The actual executable hash is printed and saved in `WORK/worker.sha256`. Paths and toolchains can change the executable digest. Retain the fresh pin independently.

Only after the worker is sealed does [fixture.rs](fixture.rs) build the four-index synthetic V5 input from 222 generated N-Triples records with one ingestion worker. It verifies the native snapshot and copies the shared dictionary to the SEG fixture. The input has 218 distinct triples. All generated fixture files must match the historical inventory. The original [registration](source/register.py.in) and [negative tests](source/test.py.in) run before the worker. The controller then writes and reopens six indexes, assembles a single disk snapshot and verifies all six scans. Expect a 10,694-byte numerical sum and a 4,192-byte SEG image. Keep the printed `seal` independently of the output directory.

## Full physical control

Use the same verified worker. Set `DB` to an immutable directory containing exactly the two regular files below from the [registered graph](../incidence-billion-01/README.md). The graph is WDBench `derived-55-v1` with 1,253,567,798 distinct numeric triples. An equivalent RDF graph with different IDs cannot pass.

| File | Bytes | SHA-256 |
|---|---:|---|
| `graph.seg` | 8,004,449,712 | `4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8` |
| `dictionary.unified` | 3,086,177,252 | `6730756e37e9a648661c884413ff0d24a26ef4805c12797bf3922105c1ab9d5b` |

Use a new output directory and log names. Set `BINPIN` to the trusted SHA-256 printed by the build. The controller requires at least 15 GiB free before each full order, caps each file at 13 GiB and stops each child after 1,800 seconds. Allow extra disk for the build and 1,057,698,336 bytes of retained directory mirrors. A host with roughly 10–12 GiB available memory is a planning estimate. Preserve partial results on failure. Retry in a fresh directory.

```sh
: "$DB" "$BINPIN"
BIN="$WORK/target/release/examples/six969"
python3.12 -IBS -Werror "$WORK/acquisition/control.py" run all \
  "$BIN" "$BINPIN" "$DB" "$WORK/all" > "$WORK/all.log" 2> "$WORK/all.err"
test ! -s "$WORK/all.err"
cat "$WORK/all.log"
```

The controller requests PSO, SOP, OPS, POS, SPO and OSP in that sequence. The worker reads each sorted `IncidenceSnapshot` stream and feeds it to the native V5 `write_index_stream` encoder. It syncs a real file, closes the source, opens `DiskIndex<3>` and decodes the entire order. Both source and decoded ID hashes must match the registered little-endian streams. The controller checks physical lengths, hashes, block boundaries, ordered last keys and identities. Four historical extents and the four-order manifest must match. It retains a detached metadata mirror and discards each successful full-size payload before starting the next order.

## Replay and compare

Use the independently recorded acquisition seal for the chosen profile and the executable pin from that run. Set `PROFILE=tiny` or `PROFILE=all`. The second form requires the completed full release. Each review writes a new directory.

```sh
: "$PROFILE" "$SEAL" "$BINPIN"
python3.14 -IBS -Werror "$TOOLS/review.py" "$PROFILE" "$WORK/$PROFILE" \
  "$SEAL" "$BINPIN" "$PROOF" "$WORK/review-$PROFILE" --history "$RESULTS"
```

[review.py](review.py) authenticates the sibling auditor and exporter, replays the full local controller records, exports the approved commitment fields and checks both proofs. The numerical summary, all six file lengths and hashes, directory identities, manifest, stream receipts and metadata mirrors must agree. Worker and platform identities are checked per run. Usage and filesystem allocation records can differ. Use the exact controller alone for a private replay before the corresponding proof is released.

```sh
python3.14 -IBS -Werror "$WORK/acquisition/control.py" replay "$WORK/$PROFILE" "$SEAL"
```

The **all** figure sums six persisted logical file lengths measured one at a time. Only **tiny** reopens six files together. The archived `pair` and `bridge` modes mix new extents with earlier ones and cannot qualify as a full run. Mirrors repeat bytes already counted in the extents. Replay authenticates retained evidence but cannot re-decode discarded payloads. Repeating native acquisition is required for that check. Keep private directories, numeric IDs and process logs outside the release. These controls do not measure lexical ingestion, simultaneous occupancy, query latency or throughput.
