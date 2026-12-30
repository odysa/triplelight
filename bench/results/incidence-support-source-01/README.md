# Reproduce the ordered support census

The [paired acquisition](../incidence-support-01/README.md) tests whether one compressed RDF relation can expose the predicates associated with a bound subject or object in numeric order. Two readers consume different physical representations of the same 1,253,567,798 triples. They stream canonical records to a verifier, which discards large outputs after hashing them. This release includes source, synthetic cases and commitments. It contains no graph, dictionary, large support stream or executable.

* The [Coarse reader](census/src/main.rs) merges compressed per-predicate heads in a loser tree and computes storage costs while streaming.
* The [independent SEG oracle](oracle/support.rs) reads the original image with positional buffered I/O and a binary heap. It shares neither a decoder nor a merge implementation with Coarse.
* The [supervisor](study/study.py) checks both streams, tiny fixtures and input identity. The [format specification](census/FORMAT.md) describes the candidate layouts. Full-image encoding sizes are models. The miniature encoder and decoder write and read actual layouts.

```mermaid
flowchart LR
    A[Verified SEG] --> B[Subject runs and object degrees]
    B --> C[Independent binary heap]
    A --> D[Verified Coarse conversion]
    D --> E[Compressed per-predicate cursors]
    E --> F[Loser tree]
    C --> G[Canonical projections]
    F --> G
    F --> H[Support and locator cost models]
    G --> I[Length, prefix and full digest checks]
    J[Tiny edge sets] --> K[Sorted reference streams]
    K --> I
    J --> L[Encode, seek and decode layouts]
    L --> H
```

## Check without a database or compiler

Run in this directory with Bash and CPython 3.12 and 3.14. The Python scripts use only the standard library. Authenticate [SHA256SUMS](SHA256SUMS) against a trusted source release before executing code. The file inventory is closed. Keep generated files and bytecode outside the package.

```sh
set -euo pipefail
umask 077
shasum -a 256 -c SHA256SUMS
for py in python3.12 python3.14
do
  "$py" -IBS -Werror release.py check
  "$py" -IBS -Werror smoke.py fixture
  "$py" -IBS -Werror smoke.py layouts
done
```

The [paired fixture](oracle/fixture.py) builds TLSEG001 and TLCRS001 images from one edge list. Its 77 predicates and 5,804 distinct triples cover duplicate input, extreme unsigned IDs, skew and ragged packed pages. All six sorted triple orders project to the same three reference hashes. There are 3,395 subject pairs, 2,852 object pairs and 4,509 pairs in their union.

The second smoke command runs the [layout audit](census/audit.py), [point probes](census/seek.py) and [degree joins](census/stars.py) on separate finite graphs. Its negative control preserves both role certificates while changing a two-edge count with a shared leaf from two to zero. Degrees suffice for several independent-leaf star counts. Requiring equality of the leaves can require the underlying edges.

## Restore the acquisition exactly

[release.py](release.py) reconstructs 40 original files, checks every archived digest and refuses to overwrite existing output. Use canonical absolute paths outside the distribution, with no symbolic links. The historical documentation is distributed as `README.md.in`. Restoration recovers its names, the old scratch label in one documentation line and a terminal blank line in `study/run.py`. The archived label is inert text. Use the commands here for current paths.

```sh
BASE=$(mktemp -d)
BASE=$(cd "$BASE" && pwd -P)
RESTORED="$BASE/original"
python3.12 -IBS -Werror release.py restore "$RESTORED"
python3.14 -IBS -Werror release.py verify "$RESTORED"
KIT=2a2fd989361eb16aa788f00e83010299694143e72c4fd4a6145932f6a954d4bb
GATE="$RESTORED/study/study.py"
python3.12 -IBS -Werror "$GATE" check "$KIT"
python3.12 -IBS -Werror "$GATE" sources "$KIT" \
  "$RESTORED/oracle" "$RESTORED/census/src"
```

The original supervisor verifies six synthetic matches and nineteen rejection cases without a worker. Its sources command authenticates [six Coarse Rust files](census/src/SOURCE.sha256), [two SEG Rust files](oracle/SOURCE.sha256), the [fixture](oracle/FIXTURE.sha256) and the [historical reference](oracle/reference.json). The manifest covers build inputs. Record a compiler receipt and fresh executable digests for a native run.

## Build both workers and run the native miniature

Use preinstalled Rust 1.100.0 on 64-bit little-endian macOS or Linux. No Cargo dependencies are needed. [driver.py](driver.py) creates its own verified source tree in a new workspace. It checks both interpreters, generates the fixture, records `rustc -vV` and builds `oracle/support.rs` and `census/src/main.rs` with edition 2024, warnings denied, overflow checks, one codegen unit and optimization enabled.

```sh
X="$BASE/acquisition"
MP=$(python3.12 -IBS -Werror driver.py mini "$X")
printf '%s\n' "$MP"
```

Keep the printed seal independently. The miniature requires six exact projection digests, eight exact malformed-input refusals with empty stdout, and an independent layout reconstruction of the Coarse dual receipt. The collector runs with CPython 3.12 and replays with 3.14. The driver checks that replay reproduces the same summary and waits for the layout check before returning the seal. Keep `$X/logs`, `$X/mini` and any incomplete output. A failed attempt requires a fresh destination.

## Repeat the full acquisition

Supply `SEG` as the immutable original numeric snapshot from [V5 conversion](../incidence-billion-01/README.md) and `COARSE` as the corresponding verified [Coarse image](../incidence-coarse-source-01/README.md). Both predicate-first triple streams must already be validated. Use trusted regular local files with no writers through any path or hard link. The supervisor checks both image hashes and lengths before and after acquisition. Shared advisory locks and file identity checks cannot stop an uncooperative writer from truncating a mapped file.

```sh
RP=$(python3.12 -IBS -Werror driver.py real "$X" "$MP" "$SEG" "$COARSE")
printf '%s\n' "$RP"
python3.14 -IBS -Werror "$GATE" replay "$KIT" "$X/mini" "$MP"
python3.14 -IBS -Werror "$GATE" replay "$KIT" "$X/real" "$RP"
```

The real run replays the miniature first and requires the same two executable digests. A new run has its own resource data and seals. The original mini and real evidence manifest SHA-256 values were `2d4ceb66b03826b8ef2bc23dde5953bf8416cdcdec238ea511dc04424892783c` and `71da3c0ab521da0d318665a8badd223bdf7320e14e1f691bb82e28565e414707`. Holders of the original stage directories can replay them through the restored gate. The [public evidence](../incidence-support-01/README.md) has an independent audit of published commitments.

## What the stream establishes

For every mode the gate runs SEG, then Coarse. Each process receives `IMAGE s`, `IMAGE o` or `IMAGE dual`. The two single-role streams have one little-endian pair of u64 values per distinct key and predicate. Dual appends two u32 local degrees. Zero represents absence and at least one degree must be positive. Records are sorted by unsigned numeric key and predicate, so comparing bytes is valid between readers using the same wire format. Sorting serialized bytes lexicographically would give a different order.

A subject run yields its full length. Strictly ordered object keys yield degrees by successive differences of posting ends. Within a predicate, merging equal role heads gives exactly one dual record. Across predicates, choosing the smallest head and replacing it with that predicate's successor preserves sorted order. The SEG implementation keeps a heap of one head per live predicate. The Coarse tournament replays only the winning leaf's path. Both require auxiliary state linear in the predicate count, with independent buffer and mapping costs.

The verifier compares total length, SHA-256 and cumulative prefixes every 96 MiB. It stores no full-graph output streams. [Historical checks](census/historical.py) corroborate the counts from the original six orders and Coarse conversion. Run from this directory in a complete results checkout.

```sh
RESULTS=$(cd .. && pwd -P)
python3.12 -IBS -Werror census/historical.py "$RESULTS" | cmp - census/historical.json
```

To reproduce the second historical audit, set `COUNTS` to the directory containing the independently regenerated `answers.tsv` and `audit.tsv` from the [packed source procedure](../incidence-packed-source-01/README.md).

```sh
python3.12 -IBS -Werror oracle/reference.py "$RESULTS" "$COUNTS" \
  "$RESULTS/incidence-extents-01/anchors.json" \
  "$RESULTS/incidence-reversible-01/evidence/frames.tsv" | cmp - oracle/reference.json
```

There are 92,498,623 subject keys and 305,877,616 object keys. Using just these counts, at least 213,378,993 object keys must add new pairs beyond the 825,288,511 subject pairs. This gives the lower bound of 1,038,667,504 in the independent reference. The [collector](study/wire.py) additionally fixes a prior endpoint union of 364,795,285 keys. That raises the lower bound to 1,097,585,173 pairs. The disjoint upper bound is 1,194,975,258. The bounds check plausibility. Agreement of independent full streams provides the stronger evidence.

## Interpreting costs

Each reader emits 19,119,604,128 bytes across the single-role calls, plus 24 bytes per dual record. These output volumes are validation work. The controller uses a 3 MiB streaming buffer and checks diagnostics and deadlines. Its elapsed time includes worker startup, pipe backpressure, hashing and waiting. CPU units are microseconds. Child maximum RSS includes mapped pages. Supervisor RSS is a lifetime high-water mark, so adding these peaks would be misleading. Snapshot hashing perturbs caches.

The candidate computes byte charges while traversing the large image. Full-scale stream agreement checks the projected membership and degrees. It does not independently validate every modeled encoder price, reconstruct missing neighbors, or establish six sorted triple indexes. A point lookup still has to resolve the remaining endpoint. This acquisition makes no query latency, ingestion or cold-cache claim.
