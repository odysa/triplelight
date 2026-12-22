# Original path shapes on three tiny graphs

This **synthetic correctness** experiment tests the complete normalized
path syntax before a separately scheduled HDT acquisition. It leaves the
[registered numeric schedule](../README.md) unchanged. It contributes no
large-graph answers, speed estimates or engine ranking. A repeated order
is another diagnostic on the same texts and graph.

```mermaid
flowchart LR
  subgraph Earlier
    Masks[Three-node masks] --> Numeric[HDT counts]
    Masks --> Typed[Typed SELECTs]
  end
  subgraph Added
    All[1,199 WDBench queries] --> Rename[Identity, injective, collapsed]
    Rename --> Grammar[Independent expression parser]
    Rename --> ARQ[ARQ parse and counting plan]
    Grammar --> Explicit[Explicit pair bags and joins]
    ARQ --> Counts[Memoized, reversed, uncached]
    Rename --> Workers[TripleLight interfaces and two external peers]
    Explicit --> Audit[Compare on each graph]
    Counts --> Audit
    Workers --> Audit
  end
```

## Construction

* **Original** uses byte-identical normalized SPARQL. Create a synthetic
  graph using the three most frequent endpoint IRIs and eight most
  frequent path properties in the text. Ties use first occurrence.
* **Injective** renames distinct IRIs within a query by order of occurrence,
  consistently across subject, path and object. The new graph uses the
  first three names as endpoints and the first eight as predicates. This
  creates cross-role overlap. Names may denote unrelated IRIs in different
  queries.
* **Collapsed** identifies every IRI with the first name, deliberately
  destroying disequalities. This stressor makes every explicit result
  nonempty. The graph has two properties including the first name.

The graph constructor places a short cycle under each property and adds
a self-loop, a canonical typed integer, a language literal and one blank
node. All 15 engine and graph combinations independently reproduced their
input as a typed bag of triples. A result with more than one blank identity
would require a more general isomorphism check.

The parser reuses only the corpus lexer and directly constructs inverse,
sequence, alternative and repetition expressions. It handles the one
forward-property exclusion inside a star as an alternative over all other
graph predicates. The star removes multiplicities inside that alternative.
The explicit evaluator is shared with the [prior tiny controls](../tiny/).
It enumerates witnesses and retains repeated rows. A guard rejects any
intermediate over 100,000 rows. Every case finished.

## Measured outcomes

The [full receipt](outcomes.json) commits the graph, question and answer
streams. It retains every differing digest without redistributing
WDBench strings, data or output terms. Each column below counts unordered
typed-bag matches out of 1,199, except the input and explicit columns.

| Image | Triples | Explicit rows | Empty | TL IDs | TL owned | TL HTTP | Jena-HDT | PyOxigraph |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Original | 28 | 866 | 858 | 1,198 | 1,198 | 1,198 | 1,186 | 916 |
| Injective | 28 | 4,085 | 409 | 1,199 | 1,199 | 1,199 | 1,198 | 1,158 |
| Collapsed | 10 | 11,723 | 0 | 1,199 | 1,199 | 1,199 | 1,199 | 1,139 |

Each image preserved the frozen counting worker's syntax classifications.
The three images × three executions × 1,199 cases give 10,791 numeric
records. All 10,566 admitted counts agree with the explicit lengths. Each
execution also retains 19 cyclic, three nested and three seedless
refusals. Forward and reversed order with memoization each produced
205, 1,325 and 1,979 hits respectively. Disabling it yielded zero hits.
Numerical agreement does not certify variable binding identities.

The one TripleLight discrepancy per surface occurs at zero-based position
558 in the original path order. The formula has an outer positive
repetition over a sequence of two stars and a term absent from the graph.
The explicit count is zero. TripleLight and Jena-HDT both returned one.
The numeric worker independently declined this shape as nested. No
admission or performance result depends on picking a side. Its treatment
under [SPARQL 1.1 path evaluation](https://www.w3.org/TR/sparql11-query/#propertyPathPatterns)
needs a distinction between an algebraic one-step application and
recursively grounding an intermediate term inside the traversal. The
typed differences on these tiny graphs are observations on these
implementations and inputs only.

## Reproduction

Use a private scratch root. Follow the
[small-suite build procedure](../tiny/README.md) with native revision
`474dde0c41a6da0a47fcd615e8b4559ccaf54444` and a server-enabled CLI.
Use the pinned WDBench checkout as `source` and the
[registered Java package](../../wd-cardinality-hdt/) with Jena 4.3.2 as
`tool`. The program checks checksums, version and corpus order, then runs
one worker at a time with no experimental switches. The server binds to
loopback for HTTP. Each native worker has 128 MiB query memory,
8 MiB cache, a 5 s timeout plus 3 s client grace, an 8 MiB response cap
and 100,000 rows. Pass a fresh output directory.
No pre-existing HDT or store is required.

```bash
set -euo pipefail
umask 077
export RAYON_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1
suite=bench/results/wd-cardinality-paths/images
shasum -a 256 -c "$suite/SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_volume_images
nice -n10 uv run --isolated --with pyoxigraph==0.5.13 \
  python -B -m docs.vldb.cardinality.volume_image_trial \
  "$source" "$out/images" --tool "$tool" --native "$release" \
  --pyoxigraph > "$out/images.json"
cmp "$suite/outcomes.json" "$out/images.json"
```

Rebuilds can change binary digests. In that case compare the `attempts`
maps separately while retaining both binary manifests. Omit an engine
option for a partial replay and preserve the corresponding denominator.
