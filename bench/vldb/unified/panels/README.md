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

Each intersection uses different lists. The medium-degree stratum
(shorter list 8–63) contributes four and five pairs respectively.
These degree thresholds are workload bins.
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

## Selection and independent answers

```mermaid
flowchart LR
    subgraph Sampled[Earlier workload]
        T[Sample triples] --> P[Adjacent posting keys]
        T --> J[Repeat a predicate on all three edges]
    end
    subgraph Supplement[Independent positive cases]
        S[Sorted coded dump] --> Q[Private SQLite relation]
        Q --> W[Shared values and triangle witnesses]
        W --> K[Freeze distinct keys and predicate triples]
        S --> F[First full pass collects outside postings]
        K --> F
        F --> A[Intersect sorted results]
        F --> E[Second full pass scans middle edges]
        A --> R[Hash outputs and counts separately]
        E --> R
        K --> R
    end
```

[The selector](witnesses.py) interprets triples as a set. Equal adjacent
rows contribute once. Subtracting $2^{63}$ from each opaque ID preserves
its unsigned order in SQLite. SQLite uses a private scratch database.
It never opens a TripleLight index.

* For each posting direction, group by potential common value. Keep
  groups with at least two keys. Choose up to 64 evenly spaced ranks
  after sorting by occurrence count and value. In each group take up to
  eight evenly spaced posting keys in lexicographic order. Consider all
  distinct pairs among those keys. Every pair has a witness. For $k>1$
  ranks among $n\ge k$ elements use $\lfloor i(n-1)/(k-1)\rfloor$
  for $0\le i<k$.
* Rank pairs by ascending overlap, shorter length, longer length and
  canonical pair. Within each shorter-list band (1, 2–7, 8–63, 64+)
  prefer the largest overlap with smallest longer list, then largest
  length ratio with largest overlap. Keep the earliest tied rank.
  Follow these choices by a largest longer and largest shorter list
  and 12 equally spaced ranks of the ordered pairs. Keep the first
  12 distinct choices or all if fewer exist.
* Count all ordered witnesses and distinct endpoints per $(s,p,q,r)$
  using self-joins. Choose up to 17 evenly spaced ranks of those with
  at least one proper witness, ordered by row count then the query key.
  If duplicate endpoints occur but none are represented, substitute the
  last query having duplicates for the penultimate selection. The
  supplement conditions on nonempty answers. It is unsuitable for
  estimating a workload's natural success rate.

[Answer verification](answers.py) uses only the coded dump and
selected keys. The first pass obtains the requested posting sets and
the outer edges of joins. For intersections it sorts the common values.
The second pass streams middle edges $(x,q,y)$ and emits a pair
precisely when $x$ and $y$ belong to the corresponding outer sets.
This preserves $(x,y)$ order for each query and every projected copy
of $y$. On full discovery both implementations must agree on list
sizes, overlap, proper witnesses and distinct endpoints.

Each row contributes its fields in little-endian unsigned 64-bit
order to a SHA-256 stream. A count is one row with two fields,
low word then high word, plus the decimal scalar. The JSON encoding
sorts object keys, uses no extra spaces and ends in one newline.
Per-query digests include this newline. The 64-bit fold rotates left
seven bits before each wrapping addition. Compare both fingerprints
and the scalar independently.

## Larger inputs

The discovery database contains the graph and three auxiliary
indexes. It can use several times the coded input space. The triangle
self-join can visit a quadratic number of pairs for a high-degree
source. SQLite may sort groups into separate temporary files. Direct
memory also includes the selected posting sets and distinct endpoints.
Both time and space can be large for a single popular posting.
Record these costs as preparation outside native ingestion and query
measurements. No billion-row feasibility follows from this fixture.

For limited scratch space use `--discovery-rows N` to select from a
leading prefix of $N$ **distinct** triples. The manifest records
the prefix size, counts used to select cases and actual full results.
Both verification passes must still hash the complete original dump.
A prefix biases the selected IDs and may have no suitable witnesses.
An empty panel fails. Small populations can yield fewer requests
and should retain their actual denominators. If even a bounded
discovery is too expensive, transfer the original coded snapshot,
query files and manifests with their recorded hashes for replay.
Keep a changed input or discovery budget under a distinct registration.

```sh
python3 -B -m unittest bench.vldb.unified.panels.test_positive
```
