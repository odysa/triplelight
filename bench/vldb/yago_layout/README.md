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
