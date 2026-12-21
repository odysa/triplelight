# Independent positive probes for the unified index trial

This supplementary panel tests intersections with a shared witness and
three-edge joins with a proper witness. Keep the original sampled
requests, including empty answers, as a separate population. Select
the positive cases once per input before observing any engine on
those cases. Never replace a failed case or use the successes alone
as the denominator. An ID answer proves neither RDF term handling
nor a complete SPARQL query.

## Frozen YAGO panels

Both [compact](yago/compact) and [expanded](yago/expanded) come from
the [YAGO 4.5.0.2 subsets](../../../results/system-yago-v1/README.md).
Attribution, source hashes, the biased selection and CC BY-SA 3.0 terms
are recorded in that release. The logical inputs here are the sorted,
coded dumps. Equal N-Triples bytes are insufficient to establish
identical dictionary codes.

| Subset | Distinct rows | SHA-256 of exact rows.bin |
|---|---:|---|
| Compact | 299,694 | `16715ad538bc4eb29eeffb3373fc9146d1801c5f441c1ddf280464f176a89380` |
| Expanded | 1,001,790 | `4282041365cd7aa9dab378f66ec1f6e9712346ae47cb741abfdacb648ec091ac` |

| File | Compact SHA-256 | Expanded SHA-256 |
|---|---|---|
| queries.json | `971913ae403878eb7622eb8faa7aedaca0fede4ab45ef02022cdfe70396aa553` | `ccff31528c191348e59b91db021de4b65b4fff321474da9c1f83b5b15717bf47` |
| expected.json | `3af83940551fe1922dcfb6568c77dd65b887efdaa31257eb97c5308437ddbc38` | `bd0787b349c59810d38479fd2b67884b2d316dc51d0d1f38a6eb13a22cf7ed7c` |
| manifest.json | `b4f5f693804b7ea975b1fefb3eafe71a743902e16e26caa6ee7f59793b552b74` | `4bb057ed65bf8dbac65c098955728593436588500957bb163bddf02b35eeb181` |

Each file pair contains 106 distinct requests, ordered as 53 adjacent
enumeration and scalar pairs. The manifest records an answer digest
and query digest for **every** slot. Compare slot, rows, digest, fold
and scalar on every trial run. The counts below exclude scalar requests.

| Enumeration | Slots per graph | Compact rows | Expanded rows |
|---|---:|---:|---:|
| Forward intersection | 12 | 20 | 45 |
| Reverse intersection | 12 | 617 | 100 |
| Predicate intersection | 12 | 14 | 14 |
| Three-edge join | 17 | 59 | 65 |

Each intersection uses different lists. The median-size stratum
(shorter list 8–63) contributes four and five pairs respectively.
Eight or more is a workload bin, with no claim about the graph median.
Seven pairs on each graph touch a list of at least 64 elements.
The compact reverse panel includes 558 matches between lists of
length 558 and 646. The expanded reverse panel includes a one-row
list probing a 1,536-row list.

The join asks for all ordered $(x,y)$ with $(s,p,x)$, $(x,q,y)$ and
$(s,r,y)$. Every selected join has a witness with three distinct
vertices. All 59 compact rows and 64 of 65 expanded rows have this
property. Keep the other expanded row too. Two queries in each panel
have more witnesses than distinct endpoints. Projecting to distinct
$y$ would lose two compact and three expanded rows.

## Replay

From the repository root, set `ROWS` to the exact coded dump. Rebuild
the candidate lists and both forms of answer, then compare all files
byte for byte. The sibling `native.json` must agree if present.

```sh
python3 -B -m bench.vldb.unified.panels.positive "$ROWS" \
    bench/vldb/unified/panels/yago/compact --check
```

For a different input provide its own pinned digest or an adjacent
`native.json` with `dump_sha256`. Use a fresh destination. Its results
belong to a different registration. On a remote host carry the same
immutable rows and applicable term dictionary or regenerate a separate
panel if their IDs change. Keep discovery and verification outside
timed trials.

```sh
python3 -B -m bench.vldb.unified.panels.positive "$ROWS" "$OUT" \
    --rows-sha256 "$SHA" --scratch "$WORK"
```
