# Three independent projected answers

The registered [HDT projection check](../../../docs/vldb/anchors/bindings.md)
returned 19 complete ordinary typed answers. All 16 Jena controls matched,
and all three targets agreed with their previously measured lengths.
The [answer receipt](../../results/wd-anchors/bindings-answers.json) and
[control receipt](../../results/wd-anchors/bindings-controls.json) retain the
registered order, result hashes, lengths, distinct counts and work counters.

| Target | Rows | Distinct rows | Duplicate occurrences |
|---|---:|---:|---:|
| `c2rpqs/462` | 21 | 12 | 9 |
| `paths/128` | 276 | 276 | 0 |
| `c2rpqs/176` | 1,134 | 1,062 | 72 |

The multiset digests retain all 1,431 rows. These three cases exhaust the
`needs_typed_path` group in the [earlier gap audit](../../results/wd-output-limits/coverage.json).
All 30 historical attempts on those IDs retain their memory-limit status.
The projection verifier uses independent HDT access and shares some code
with the earlier length counter. Its target selection was retrospective.

## Evidence

The original reverse index was retained. Its build receipt was missing.
A new private assertion supplied the expected HDT and index SHA-256 values
from the [registered plan](../../results/wd-anchors/bindings-plan.json).
Both retained files were checked against those values. The acquisition
also rehashed both files before opening them and checked their identities
again at exit. The reverse index SHA-256 was
`7379f2c2fc052512364c0bc48e45b1dbf40dd438cec478e4dcc84b10608c24ce`.
No index build time is inferred. The tiny fixture and registered plan matched
their frozen bytes. Acquisition, private review and the separate transcript
replay all yielded the same answer receipt.

Public replay verifies the registered Java source and dependency commitments,
ordered IDs, Jena controls, independent lengths, graph metadata, work counters
and aggregate answer digest. The underlying RDF terms remain private.
A private replay additionally recomputes the typed bags from the original
projection transcript. It requires the acquisition directory containing
`tiny.json`, `plan.json`, `answers.json`, `review.json` and `pass/`.

```mermaid
flowchart LR
    subgraph Existing
        HIST[Original independent references] --> V1[Version 1]
        REG[Registered projection] --> CHECK[Private HDT verification]
    end
    subgraph Added
        CHECK --> GATE[16 controls and 3 target lengths]
        V1 --> EXT[Disjoint answer extension]
        GATE --> EXT
        EXT --> V2[Version 2]
        V1 --> PACK[Recheck the exact reference generation]
        V2 --> PACK
    end
```

## Reproduction

The public tests run from the repository root. For a private export, use the
[pinned source checkout](README.md) and a fresh output file. Add
`--replay "$PRIVATE"` to either export command to check the private transcript.

```sh
python3 -B -m unittest bench.vldb.wdbench.test_gap_bindings
WDBENCH="$CHECKOUT" WDBENCH_BINDINGS="$PRIVATE" python3 -B -m unittest bench.vldb.wdbench.test_gap_bindings bench.vldb.wdbench.test_gap_pack
python3 -B -m bench.vldb.wdbench.gap_bindings "$CHECKOUT" "$OUT/ordinary-v2.json"
python3 -B -m bench.vldb.wdbench.gap_bindings "$CHECKOUT" "$OUT/isolated-v2.json" --isolated-bnodes
```

The [run audit](gap_pack.md) selects the exact generation by file digest.
Version 1 remains byte-identical. Version 2 adds only the three ordinary
targets, bringing the reference sets to 1,223 ordinary and 1,224 isolated.
Both include 1,222 answers at or below 100,000 rows. The separate byte
limit and worker budget may still prevent a complete comparison.
