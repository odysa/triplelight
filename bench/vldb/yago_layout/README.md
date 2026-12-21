# Factorial storage audit on two YAGO subsets

## Predeclared design

Hold the graph bytes, binary and advisory memory budget fixed. Compare
all 16 subsets of four build controls and six additional POS controls.
This is a local ARM64 diagnostic with a single load per cell. Store
lengths can be compared exactly for these two projections. Time, memory
and disk peaks are descriptive and share a host with unrelated work.

| Symbol | Setting | Interpretation |
|---|---|---|
| A | `TL_ADAPTIVE=all` | Allow adaptive gap and local dictionary lanes |
| S | `TL_SHARED_POS=share TL_POS_CALL_BYTES=64` | Transpose into POS, applying an explicit reference gate |
| T | `TL_TERM_PACK=iri` | Try zstd on IRI blocks, retain the shorter encoding |
| R | `TL_BUILD_RUNS=packed` | Stage sorted compact triples as packed runs |

`base` uses none of these settings. `ASTR` uses the same builder as
[the HTTP candidate](../yago_http/policy.json). Each extra control
starts from TR or ATR and adds just one of the following POS settings.

* `scatter` uses `TL_SHARED_POS=transpose` and local payloads.
* `free` uses `TL_SHARED_POS=share` with the price variable absent.
  Every representable interval can be selected.
* `zero` uses `TL_SHARED_POS=share TL_POS_CALL_BYTES=0`. The reader
  must still pay for the descriptor and every complete donor frame.

Sort the 16 arm names by SHA-256 of the UTF-8 string `YAGO/6/` plus
that name. Follow them with the six extra controls in the above order
for TR, then ATR. Reverse the complete schedule on expanded. For each
attempt hash the input before the timer, build with one thread in
external-sort mode and a 256 MiB advisory budget, then inventory the
closed files. Retain private immutable verification links for this
graph only and decode them after all its loads. A 15 GiB host reserve
has 1 GiB of admission headroom for a native build. Stop on observing
less than 512 MiB headroom. Sample every 50 ms. Dedicated temporary
allocations, total workspace growth and final allocated bytes are
recorded separately. The temporary verification cache is outside
the measured load workspace.

```mermaid
flowchart LR
  subgraph Before
    N[Canonical YAGO graph] --> H[One candidate snapshot and HTTP transfers]
    N --> P[Direct sorted ID proof]
  end
  subgraph After
    N --> M[16 build arms and six POS controls]
    M --> F[Inventory and per-file digests]
    F --> D[Decode all dictionary entries and all four orders]
    P --> L[Lexical IDs and sorted permutation proofs]
    L --> D
    L --> I[Predict exact POS to OSP intervals]
    D --> C[Match manifests and priced references]
    I --> C
    C --> E[Factor effects, refusals and overlap]
  end
```

## Physical comparator

Sort exact SPO rows stably by predicate to obtain PSO. Stable sorting
SPO by object gives OSP. Stable sorting OSP by predicate gives POS.
A POS block is representable by a 22-byte descriptor exactly when the
corresponding OSP ranks are consecutive in the same order. For a block
of at most 256 rows this touches one or two complete OSP donors. The
reference charge on this builder is the 22-byte descriptor plus all
donor payload bytes plus a nonnegative call debit, when present. It
must fit the smaller of the V5 ceiling and `27 + 24n` for `n` rows.
The V5 ceiling is recomputed from first-column gaps and the smaller
of plain and tag-rotated ranges for each other lane. The gate uses
this V5 comparator even with adaptive lanes enabled.

Physical file bytes charge one stored descriptor per selected block
and retain OSP. The counterfactual read model prices all donors per
reference and also reports the union of touched donors, with no
assumption about the query cache. A small POS file alone proves
neither an I/O saving nor a wall-time improvement. The offline
selection compares every predicted descriptor with its decoded rank
and skip, including the short last frame and overlap.

The [dictionary checker](terms.py) independently ranks canonical bytes
from these two pinned, blank-node-free graphs. Every tagged ID must
resolve to that lexical rank and kind. Blocks have increasing IDs,
strict lexical order within a kind, matching fences, valid hashes and
bounded exact frame coverage. Matching the total term count then proves
a bijection. Validate every distinct physical index by CRC, monotonicity,
descriptor checks and the SHA-256 of its full decoded little-endian row
stream. Bind all five directory identities to the original manifest.
This checker is specific to the pinned RDFDID04 and RDFSNAP6 layouts.

## Reproduction

Use the [HTTP experiment](../yago_http/README.md) instructions for
`$YAGO_WORK/panel`, the two original ID `$packets` and the pinned
`$CANDIDATE` executable directory. Prepare an independent source
checkout at [930ae6ff](https://github.com/odysa/triplelight/commit/930ae6ff4f5b991a385c387f9a55a5103b3aa1c9)
for the production export reader. In that checkout run the following
with a private empty `$WORK` directory.

```sh
CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_TARGET_DIR="$WORK/reader" \
  cargo +1.100.0 build --manifest-path bench/vldb/unified/production/Cargo.toml \
  --locked --release --bin production-dump
reader="$WORK/reader/release/production-dump"
```

Return to this checkout. Use Python 3.14 or newer with standard
`compression.zstd` support for the independent term checks. Run the
following serially for each trial in a new output directory. Neither
an RDF engine nor network access is required for the final archive
tests alone.

```sh
suite=bench/vldb/yago_layout
evidence=bench/results/system-yago-v6
for trial in first second
do
  terms="$WORK/$trial-terms"
  out="$WORK/$trial-grid"
  nice -n 10 python3 -B "$suite/retain.py" "$YAGO_WORK/panel" "$CANDIDATE" "$reader" "$terms"
  nice -n 10 python3 -B "$suite/terms.py" "$YAGO_WORK/panel" "$packets" "$terms" "$terms/proof.json"
  nice -n 10 python3 -B "$suite/layout_grid.py" "$YAGO_WORK/panel" "$packets" "$CANDIDATE" "$terms" "$out"
  python3 -B "$suite/analyze_layout.py" "$out/ledger.json" "$out/report.json" --pack "$out/new.json.gz"
  python3 -B "$suite/analyze_layout.py" "$out/ledger.json" "$evidence/summary.json" --compare "$evidence/ledger.json.gz"
done
```

The export step verifies every encoded SPO row via the pinned reference
digest and keeps `MANIFEST` and `dictionary.unified` separately.
The pair is input to downstream term readers and is insufficient to
open a standalone native index. The standalone term proof is optional
when running the full grid because each graph's distinct dictionaries
are checked there too. Only the two finite graphs, versions, source
spellings and layouts in this study are supported.

The public [report](../../results/system-yago-v6/) preserves both
grids. Recheck the assignments, controls, counts, term proofs,
manifest composition, frame sizes, donor ranks, price ceilings and
byte decomposition without rebuilding as follows.

```sh
python3 -B -m unittest discover -s "$suite"
python3 -B -m unittest discover -s bench/vldb/wdbench -p test_packed_oracle.py
python3 -B "$suite/analyze_layout.py" "$evidence/ledger.json.gz" "$evidence/summary.json"
python3 -B "$suite/analyze_layout.py" "$evidence/replica.json.gz" "$evidence/replica.json"
```

The stored ledgers contain hashes, intervals, frame lengths and
resource measurements. A fresh build is required to recheck the CRC
and lexical bytes themselves. The exposure of different cached data
and overlapping activity on the shared host prevents a portable
timing estimate. Replaying machine reports never adds replicas or
replaces failures.
