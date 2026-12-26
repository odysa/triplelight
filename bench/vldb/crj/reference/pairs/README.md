# Independent two-column HDT diagnostic

The [registration](../../../../results/wd-hdt-pairs/registration.json)
selects three unverified original SELECTs outside the
[43-case ARQ panel](../../../wdbench/blank_reference.md).
There is no dependency on the outcome of that panel or its path-first sensitivity.
The source is the mapped HDT. No TripleLight snapshot, optimizer, candidate bindings
or rewritten SELECT supplies a result.

## What can change

The [published aggregate](../../../../results/wd-output-limits/wildcard.json)
has 2,389 exact lengths, including 1,123 above 100,000. The
[scope check](../../../wdbench/hdt_pairs_scope.py) reconstructs a disjoint partition
of the other **1,266** from earlier receipts.

| Existing evidence within the row cap | Cases |
| --- | ---: |
| Historical ordinary references | 1,218 |
| Independently empty diagonal result | 1 |
| Positive cases in the earlier three-answer binding study | 3 |
| Registered original isolated-blank panel | 43 |
| Remaining byte refusal, `c2rpqs/285` with 87,054 rows | 1 |

The last 44 assignments above are selected by prior evidence. Membership
alone supplies no new typed answer. The historical ordinary set also has a
709,993-row case outside this table.

In the pinned files 29 original queries have one of the two selected textual
shapes after replacing IRI tokens. Eight already have ordinary answers, five
belong to the original blank panel and thirteen have independent counts above
the row cap. This leaves at most **three** new typed answers for these shapes.

| ID | All ten historical schedules | Earlier independent path attempts |
| --- | --- | --- |
| `c2rpqs/504` | Blank rejection | Timeout, search limit |
| `c2rpqs/507` | Blank rejection | Two timeouts |
| `c2rpqs/469` | Memory refusal | Timeout |

The first two cases reached complete JSON responses in all ten schedules.
No exact size follows from a native rejection. The memory probe may also exceed
a delivery limit. Keep its outcome separate. The three assignments cannot show
how many answers a different engine would deliver.

## Why the original bags are preserved

```mermaid
flowchart LR
  subgraph Prior
    A[Original SELECT] --> B[Numeric path attempts]
    B --> C[Search or time refusal]
  end
  subgraph Diagnostic
    A --> D[Verify projected slots and parse the same query]
    D --> E[Intersect two endpoint sets]
    D --> F[Count hidden witnesses by subject]
    E --> G[Emit every projected pair]
    F --> G
    G --> H[Typed validation and separate protocols]
  end
```

[HdtPairs](HdtPairs.java) uses the existing ARQ path parser and the marker
check in [AnchorPlan](../anchors/AnchorPlan.java). The marker copy verifies
slots only. Evaluation uses the original query. The restricted grammar has
a fixed-predicate projected edge, a shared subject and either a closure
intersection or one private intermediate. The checker refuses different
projections, alternatives between complete branches and unanchored forms.

* For each fixed inverse positive path, follow the reversed route from its
  constant endpoint. The endpoint set includes the starting node exactly
  when a positive cycle returns to it. Alternatives and repeated walks to
  one node contribute one endpoint. A subject satisfies both tests exactly
  when it belongs to both sets. Emit its direct edges once each.
* For a sequence, walk the closure backwards from its fixed endpoint.
  For each reached intermediate, scan incoming prefix edges and increment
  the associated subject count. That count equals the number of distinct
  intermediate witnesses for the subject. A projected edge with that subject
  appears once for each witness. Grouping the counts changes no multiplicity.

The reader shares [VolumeGraph](../volume/VolumeGraph.java) and
[VolumeReach](../volume/VolumeReach.java) with the earlier path counter.
These checks are independent of TripleLight but share HDT and syntax code with
that counter. The three historical typed controls cover an empty closure,
a positive closure and a hidden sequence. There is no prior typed control for
the exact two-closure intersection.

## Reproduction

Use a local POSIX host, Python 3.11+ and JDK 17 or 21. Set `CHECKOUT` to the
private WDBench checkout containing `Queries/`, `HDT` to the verified uncompressed
source and `FOQ` to the existing private reverse-index directory. Use an absolute
private `WORK` directory and a fresh output. The [WDBench setup](../../../wdbench/blank_reference.md#collect-on-a-local-posix-host)
documents separate index construction when needed. The 32 registered runtime
JARs include hdt-java-core and hdt-jena 3.0.10, ARQ 4.3.2 and slf4j-nop 1.7.30.

Run from the repository root. Skip the Maven step when the tool is provisioned.
For a populated offline Maven cache, provision an empty tool directory as follows.

```sh
TOOL="$WORK/jena"
mkdir -p "$TOOL/lib"
mvn -o -B -ntp -f bench/vldb/wdbench/jena/pom.xml \
  org.apache.maven.plugins:maven-dependency-plugin:3.8.1:copy-dependencies \
  -DincludeScope=runtime -DoutputDirectory="$TOOL/lib"
```

Both syntax checking and collection compile all registered sources with
`javac --release 17` into a fresh temporary class directory. Neither writes to
the query checkout. The first three checks require no graph.

```sh
pair=bench.vldb.wdbench.hdt_pairs
python3 -B -m "$pair" register "$CHECKOUT" |
  cmp - bench/results/wd-hdt-pairs/registration.json
WDBENCH="$CHECKOUT" python3 -B -m unittest bench.vldb.wdbench.test_hdt_pairs
python3 -B -m "$pair" syntax "$CHECKOUT" --tool "$TOOL"

OUT="$WORK/hdt-pairs"
python3 -B -m "$pair" collect "$CHECKOUT" "$OUT" \
  --tool "$TOOL" --store "$HDT" --index "$FOQ"
python3 -B -m "$pair" verify "$CHECKOUT" "$OUT"
```

The worker verifies the original graph and reverse index before collection,
checks all 55 substitutions and reports graph size after each start. The
supervisor also checks file identity, length and modification time on return.
The fixed Java heap is 4 GiB with two active processors. Mapping and Python
decoding consume additional memory. There is no data-sized sort or spill.
The subject count array needs roughly 353 MiB at this scale.

Allow 60 seconds for each evaluation and two seconds of client grace.
Graph verification and startup are separate. The existing path meter limits
searches to 20 million, visits and discoveries to 150 million each, and live
path items to 67,108,864. Other internal work limits appear as `unsupported`.
The 100,000-row and 32 MiB ceilings apply to the complete two-column frame.
The decoded compact JSON must fit 32 MiB independently. This diagnostic
uses a different transport from HTTP. It establishes no HTTP byte budget
or timing comparison.

All three controls must match. Otherwise the capture marks all targets
unattempted and returns exit code 2. Inspect `report.json` for target coverage,
including overflows, timeouts and disagreements. No answer is admitted from
a partial frame. A prior blank rejection followed by a named-only result
is recorded as `missing_blank`. A row binding two distinct blanks is
`unsupported_bnode`. Complete named-only answers go to `ordinary.json`.
Complete isolated-blank answers go to `isolated.json`, which requires the
separate runner option `--isolated-bnodes`. The two files contain disjoint
additions. Both pass through the existing same-graph reference loader.

Verification reconstructs the reports from the original query hashes,
`runtime.json` and `samples.jsonl`. It cannot reevaluate the graph from
redacted digests. Keep the private files local and collect again to reproduce
the actual evaluation.

If export failed **after** collection and the source identity check completed,
rebuild the documents in a fresh directory from the complete `runtime.json`
and `samples.jsonl`. This command validates the assignment and all controls,
then copies both records byte for byte. A truncated ledger cannot be exported.
Keep the original capture and its collection log.

```sh
FRESH="$WORK/hdt-pairs-replay"
python3 -B -m "$pair" export "$CHECKOUT" "$OUT" "$FRESH"
python3 -B -m "$pair" verify "$CHECKOUT" "$FRESH"
```
