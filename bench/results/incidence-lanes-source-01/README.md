# Batching inverse lookups on compressed RDF

The [paired experiment](../incidence-lanes-01/README.md) asks when a join benefits from grouping outstanding inverse lookups by source block. The storage image stays fixed. This packet contains the changed worker code, synthetic cases and an exact route to the preregistered collector. The [earlier packed worker](../incidence-packed-source-01/README.md) supplies five unchanged Rust files, the independent SEG oracle and the procedure for regenerating four historical work tables.

## What changes

For one fixed predicate, count the bindings of `?x P ?a . ?x P ?y . ?b P ?y` over an RDF set. Reusing a triple in more than one role is legal. Each central edge contributes the product of its subject and object degrees, written `s(x)d(y)`. The kernel first sums `s(x)²` over subjects. It then owes `s(x)(d(y)−1)` per edge. That split lets it skip inverse reads for singleton objects. It can also resolve a contribution from a known block weight.

```text
Earlier joint worker
  packed postings → block and count → immediate inverse lookups → sum

Forced staging
  packed postings → block and count → lane of 256 or 2,048 slots per block
                                      ↓ full stripe or final tail
                                      ordered inverse lookups → sum
```

In [stage.rs](candidate/join/stage.rs), each unprocessed slot holds the positive correction factor `d(y)−1` or zero for a position already settled. The block cursor counts every appended position, including zeros. Each full stripe drains in the original order within that block. A final partial stripe starts at the cursor minus its length. Consequently each nonzero slot addresses exactly its original inverse ordinal. Independent blocks may drain in any order because the result is an exact integer sum. This argument assumes an authenticated valid image. Skipped fields receive no additional validation.

With `n` edges, block size `2^b`, `q = ceil(n/2^b)` and lane width `W`, an active stage adds `4qW` bytes of scratch and `8n` logical bytes of slot reads and writes, plus initialization. The two targeted frames alone require 3,096,599,560 logical slot bytes before initialization. Source word counts exclude this traffic. The potential gain comes from locality. Neither logical bytes nor peak resident memory measures actual cache misses.

[Routing](candidate/main.rs) chooses the packed joint path for `4g > n` and guard otherwise, with `g` distinct objects. Hybrid switches to forced staging on the joint path for `b = 18`, `n ≥ 2^26` and `4g < n`. The threshold was chosen after seeing the two large frames. Hybrid versus simple therefore combines a backend change with batching. Only forced stage versus joint holds the backend fixed. Report the arms, both orders and both passes separately, including regressions. The scope is one count operator on 4,339 inverse-mode predicates out of 8,604. Claims about full SPARQL, ingestion, HTTP or unseen graphs would require separate evidence.

## Verify without graph data

Run from this directory in Bash on a 64-bit little-endian macOS or Linux host. Authenticate [SHA256SUMS](SHA256SUMS) against the trusted release before executing code. Use physical absolute paths without symlinks, trusted tools, immutable local inputs and a fresh private workspace outside both packets. If the packed source is elsewhere, pass `--base "$PACKED"` before each `release.py` subcommand.

```sh
set -euo pipefail
umask 077
X=$(mktemp -d)
X=$(cd "$X" && pwd -P)
for py in python3.12 python3.14
do
  "$py" -IBS -Werror release.py check
  "$py" -IBS -Werror acquisition/checks.py >"$X/$py.check"
  "$py" -IBS -Werror smoke.py offline >"$X/$py.expected"
done
cmp "$X/python3.12.check" "$X/python3.14.check"
cmp "$X/python3.12.expected" "$X/python3.14.expected"
python3.12 -IBS -Werror release.py source "$X/small"
SRC="$X/small/candidate"
(cd "$SRC" && shasum -a 256 -c SOURCE.sha256)
```

[release.py](release.py) verifies the packet and reassembles the ten-file [worker inventory](candidate/SOURCE.sha256) by matching both manifests and every borrowed file digest. The [collector inventory](acquisition/SHA256SUMS) commits to the original files. The public copy omits the historical control tables, removes a final blank line in `audit.py` and spells out the physical temporary directory in its README. Restoration reverses both text changes and checks the original hashes. The offline check verifies every available source and the four commitments. Verification of control payloads requires the restore step below.

## Native synthetic checks

Use the Rust standard library. Keep compiler flags, compiler identity, binary digest and source pin together for each new build. Paths, target and toolchain can change binary bytes.

```sh
rustc +1.100.0 -vV >"$X/compiler"
rustfmt +1.100.0 --edition 2024 --check "$SRC/main.rs"
rustc +1.100.0 --edition=2024 -Dwarnings -Coverflow-checks=yes \
  --test "$SRC/main.rs" -o "$X/tests"
"$X/tests" --test-threads=1
BIN="$X/worker"
rustc +1.100.0 --edition=2024 -Dwarnings -Coverflow-checks=yes \
  -Ccodegen-units=1 -O "$SRC/main.rs" -o "$BIN"
(cd "$X" && shasum -a 256 compiler worker small/candidate/SOURCE.sha256 >build.sha256)
BH=$(shasum -a 256 "$BIN" | cut -d' ' -f1)
python3.12 -IBS -Werror smoke.py "$BIN" "$BH" "$X/smoke" >"$X/observed"
cmp "$X/python3.12.expected" "$X/observed"
(cd "$X/smoke" && shasum -a 256 -c "$X/observed")
```

[Native tests](candidate/join/stage/tests.rs) exercise route ties, full and partial drains, a corrupt inverse slot and the allocation cap. The [preflight](smoke.py) checks all thirteen trace streams byte for byte against the Python model on 546 inverse predicates, with one excluded forward predicate. It also requires twelve precise refusals. The official acquisition repeats all tests through its own 38-worker pilot, including the two-pass runs.

## Restore the full campaign

1. In a separate workspace, follow the [packed source instructions](../incidence-packed-source-01/README.md) through the `trace` stage, including its replay. Stop before optional axes and timing. Use the independent SEG oracle to reproduce `TRUTH` and retain `PLAN` and `IMAGE`. Keep all three files immutable. A shared lock cannot prevent replacement or truncation by another writer.
2. Set `CONTROLS` to the resulting physical `trace` directory with `guard.tsv`, `stream.tsv`, `anchors.tsv` and `joint.tsv`. These are untimed work counters. Their hashes in the [prior manifest](acquisition/prior.sha256) must match exactly. New machine and clock records have separate seals. Alternatively supply a directory containing the four original `prior.ARM.tsv.gz` archives.
3. Return to this directory with the small build variables intact. Restore into a fresh location. Restoration checks the uncompressed and compressed hashes. Recompression uses gzip level 9, zero mtime and the historical OS byte selected by exact digest. A different zlib encoder can fail that check. Retain the failure and use the original archives if available. Never substitute a newly measured lane trace or change a commitment.

```sh
(cd "$X" && shasum -a 256 -c build.sha256)
python3.12 -IBS -Werror release.py restore "$CONTROLS" "$X/full"
SRC="$X/full/candidate"
K="$X/full/acquisition"
KIT=c32d800588d8efc0fbaee35265b0c1a8a848898496ec5a35d63a0b97b17aa1b7
OUT="$X/campaign"
cmp "$SRC/SOURCE.sha256" "$X/small/candidate/SOURCE.sha256"
python3.12 -IBS -Werror "$K/gate.py" check "$KIT"
```

Run the shell block in the [registered procedure](acquisition/README.md#replay), using the restored `K` and `SRC` and the variables above. The mandatory sequence is mini, freeze, trace and time. Run timing alone in an idle window. Each optional schedule requires its own separate window. Record every stage seal externally, replay with the second interpreter, and retain all failures. Do not combine pass, kernel and process clocks. Caches are uncontrolled and the image is hashed before the run. The public results packet has an independent audit and needs no local graph.
