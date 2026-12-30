# Joint degree tables for repeated count queries

This packet makes one trade-off measurable. A three-edge count can spend time scanning all incidences, or pay once to summarize the endpoint degrees of each edge. The summary loses vertex identity. Its useful scope is the family of additive degree queries. The accompanying experiment measures construction, stored bytes and repeated scans separately.

For predicate P, draw one row per subject and one column per object. Give each occupied position its row and column degrees d and e. Let h(d,e) count positions with that pair. A central edge with d row choices and e column choices contributes d e solutions to the pattern below under ordinary bag semantics. The two other edges may equal the central edge. The pattern uses fresh variables, no filters and one fixed predicate throughout.

```sparql
SELECT (COUNT(*) AS ?n) WHERE {
  ?s <urn:example:P> ?o .
  ?s <urn:example:P> ?x .
  ?y <urn:example:P> ?o .
}
```

The numeric Q11 test computes this count by summing d e h. The batch also computes Q21, Q12, Q22, the wedge count, three degree predicates and the maximum product. These kernels operate on a registered numeric graph. They exclude SPARQL parsing, planning, HTTP transfer and term decoding.

```text
immutable SEG
    +-- subject runs + object ends + forward labels  --> counts and occupied cells
    +-- subject runs + object ends + inverse slots   --> independent reverse reduction
                                                              |
                                       require identical answers and occupied cells
                                                              |
                                      +-----------------------+----------------------+
                              full sparse varints                         per-frame selection
                                                                  full or paid margins + interior
                                      +-----------------------+----------------------+
                                                              |
                              reconstruct every frame, compare controls, then scan
```

Both traversals share the same underlying snapshot and related SEG projection code. The reverse routine establishes a permutation of the forward slots and never reads the forward label payload. Agreement on degree pairs cannot establish equality of all neighbors. On real data a separate check regenerates the entire histogram and per-frame control table, including prior Q11 answers, against the authenticated histogram receipts. The controls cover 8,604 predicates and 1,253,567,798 edges. The original upstream oracle and the snapshot remain trusted inputs.

## Source check without graph files or a compiler

Run from this directory using a trusted Unix installation of CPython 3.12 or 3.14. Supply the independently recorded SHA-256 of this directory's `SHA256SUMS` as PIN. The convenience script can compute a local consistency digest if PIN is absent. Authentication requires a separate trusted digest.

```bash
set -euo pipefail
umask 077
K=$(pwd -P)
printf '%s  SHA256SUMS\n' "$PIN" | shasum -a 256 -c -
shasum -a 256 -c SHA256SUMS
PIN="$PIN" PYTHON=python3.12 bash verify.sh
PIN="$PIN" PYTHON=python3.14 bash verify.sh
```

The static check authenticates and restores 38 original files in temporary storage, rejects 18 source or formatting errors, and runs the frozen collector's synthetic Python checks. They exercise 29 invalid cases and a 521-frame fixture with 7,023 edges, 1,539 occupied cells and Q11 of 4,358,041. Twelve algebraic vectors check the wire design separately. Some exercise numeric boundaries outside realizable simple graphs. No native program runs in this check.

## Replay a released measurement

For the companion `incidence-joint-01` packet, use the directory holding `EVIDENCE.sha256`, `receipt.json` and `cells.gz` as DATA. Set PPIN, APIN and TPIN to the separately recorded release, acquisition and timing digests. Each pin authenticates the corresponding evidence manifest. Use the companion's published pins and data path. The full replay streams the released occupied cells, with no SEG image or private directories.

```bash
PIN="$PIN" PYTHON=python3.14 bash "$K/verify.sh" \
  --evidence "$DATA" --evidence-pin "$PPIN" \
  --acquire-pin "$APIN" --time-pin "$TPIN"
```

The default evidence profile is real. Supply `--profile tiny` only with a separately generated synthetic capsule. Replay calculates all moments with Python integers, derives both candidate encodings and their exact byte commitments, verifies the original controls and checks the schedule, resource counters and timing arithmetic. It reconstructs the original manifest digests using a commitment to the private registration. Historical process execution, upstream raw evidence and boot identity cannot be reconstructed from the capsule alone.

## Optional synthetic build and campaign

Use a fresh external path with an existing parent in WORK. Supply a locally installed Rust 1.100.0 toolchain selected through rustup. The exercise runs on a supported 64-bit Unix host using only synthetic input. Allow the collector's 2 GiB free-space floor. Preserve the working directory on both success and failure.

```bash
python3.12 -IBS -Werror "$K/exercise.py" --pin "$PIN" --out "$WORK"
```

This wrapper restores the source, compiles three workers, runs unit and malformed-input checks, and executes the tiny two-stage controller and portable replay. Each release compilation uses the following flags, including the reverse oracle.

```bash
rustc +1.100.0 --edition 2024 -Dwarnings -Coverflow-checks=yes -Ccodegen-units=1 -O "$ENTRY" -o "$BIN"
```

The entry points are `jointbuild1291/main.rs`, `jointoracle1292/main.rs` and `jointwire1293/public/src/main.rs`. The binaries use the Rust standard library. The Python programs use the standard library and the included sibling modules. The synthetic builder's pack module and the projection readers are retained copies. No external workspace source or dependency download is required. The original worker builds and tiny end-to-end run qualified the interface. The wrapper is a reproduction recipe. Its synthetic process clocks are unsuitable for real performance claims.

## Holder acquisition

Only a holder with the registered SEG and the complete prior histogram evidence can run the real campaign. Use an isolated Apple Silicon Darwin boot. Exclude writes, truncation and competing jobs. Use canonical paths and new output directories. The workflow below reuses a successful synthetic build, whose binaries must be checked against the separately retained build record.

```bash
WORK=$(cd "$WORK" && pwd -P)
BUILD_SRC="$WORK/source/jointbuild1291"
ORACLE_SRC="$WORK/source/jointoracle1292"
WIRE_SRC="$WORK/source/jointwire1293/public"
DRIVER="$WORK/source/jointdriver1308/public"
KIT=552214550140d2846a4e5f4a1bb33f28fddb3f38f54d913beb819da064baad3f
FWD="$WORK/forward"
REV="$WORK/reverse"
WIRE="$WORK/wire"
(cd "$WORK" && shasum -a 256 -c BINARY.sha256)
python3.12 -IBS -Werror "$DRIVER/gate.py" sources "$KIT" "$BUILD_SRC" "$ORACLE_SRC" "$WIRE_SRC"
```

Then follow the [collector instructions](jointdriver1308/public/README.md) from DRIVER. Bind the approved executable digests, real SEG, HIST and its externally trusted HPIN. Use fresh paths for each registration and native phase. Keep registration, acquisition, timing and publication pins separate. The local publish action prepares redacted files for review. Its degree matrices still reveal aggregate correlations by predicate ordinal. Keep all private paths, failed attempts, toolchain receipts and raw worker logs out of the release. Any refusal, unissued assignment or missing seal disqualifies a speed comparison.

## Interpretation and provenance

* The sparse code stores every occupied cell. The adaptive file can delete the minimum-degree row and column by paying for both complete margins. After subtracting the interior, each remaining nonpivot degree has only one possible opposite degree. Both residual corner masses must agree. Choosing the minimum coordinates gives a nonnegative expansion of Q11 and permits direct evaluation without filling in the border.
* Each selected frame uses the smallest of the complete baseline, sparse interior and dense interior candidates, with exact lower-bound pruning. Storage figures refer to the additional table. Include construction and the original graph when pricing an application. The combined wire builder produces both alternatives in one process. Its entire cost cannot be attributed to either encoding alone.
* The controller issues 12 fresh processes in two mirrored blocks. Every process warms once and performs two measured sweeps. Compare decoder time, the warm-up and total process wall separately. The process includes opening and model-specific preflight. Worker scratch and wait4 peak RSS have different scopes. Cache residency is uncontrolled. This design supplies no physical cold-cache result or tail latency estimate.
* [Forward worker](jointbuild1291/README.md), [reverse worker](jointoracle1292/README.md) and [wire format](jointwire1293/public/README.md) document their original interfaces. [SOURCE.sha256](SOURCE.sha256) records the four manifest digests after restoration. The frozen controller stays runnable directly. Rust sources and the other three nested manifests are inactive `.in` members. Two forward helpers each have one extra historical final LF, restored and checked before use. No other bytes change. For source-only extraction run `python3.12 -IBS -Werror restore.py --pin "$PIN" --out "$FRESH"`.
