# Independent counts for disconnected WDBench OPTIONAL patterns

A completed COUNT can validate the multiplicity of an answer
even when materializing its SELECT bag exceeds the output cap.
The [earlier registration](factor_compressed_verified.md)
distinguished 18 questions without an independent length and
29 controls. This separate evaluator takes the original SELECT
and reads the source HDT through an independent implementation.
The 18 and 29 keep their original roles throughout.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[Original SELECT] --> B[Earlier engine receipts]
        B --> C[11 native lengths and 7 unknown]
    end
    subgraph After
        D[Original SELECT] --> E[ARQ syntax check]
        F[Validated HDT and private reverse index] --> G[55 replacements in the dictionary view]
        E --> H[Enumerate compatible mappings]
        G --> H
        H --> I[Multiply independent component lengths]
        I --> J[Typed COUNT]
        I --> K{Small complete bag?}
        K -->|yes| L[Validate typed SELECT]
        K -->|no| M[Record materialization limit]
        J --> N[Compare only after the independent capture]
    end
```

## Reference semantics

Use [ARQ syntax traversal](https://jena.apache.org/documentation/query/manipulating_sparql_using_arq.html)
to parse the SELECT. The [recognizer](factor_hdt/QueryShape.java)
accepts SELECT * without modifiers or dataset clauses, a mandatory
basic graph pattern and flat OPTIONAL groups. Predicates must be
IRIs. Subjects and objects must be variables or IRIs. Every atom
has a variable. Blank-node syntax, literal constants, paths,
filters, repeated use of a variable introduced by an earlier
OPTIONAL, unsupported clauses and more than 32 atoms decline.
Result variables may still bind to literals and blank nodes.

Partition the mandatory atoms by variable connectivity. Each
OPTIONAL must share variables with exactly one component.
A variable private to an OPTIONAL cannot occur outside that
group. These conditions give each component a disjoint
variable set after attaching its groups. The [interpreter](factor_hdt/HdtBag.java)
uses its own nested loops with one mutable binding and
[HDT numeric triple searches](https://github.com/rdfhdt/hdt-java/blob/v3.0.10/hdt-api/src/main/java/org/rdfhdt/hdt/triples/Triples.java).
The smallest available HDT estimate can choose the first
mandatory iterator. Only successful iteration supplies counts.

For a conjunction, seek the next atom under the current binding,
recurse for every matching triple and restore the unbound
variables on return. This enumerates each compatible extension
once per input occurrence. A self-loop requires equality after
role conversion. When an OPTIONAL has no complete extension,
continue with the current binding once. Otherwise continue
once per extension. This implements the SPARQL
[LeftJoin rule](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin)
for this expression-free fragment, including grouped failure,
shared terms and bag multiplicity.

Variable-disjoint components combine by Cartesian product.
Every pair of mappings is compatible. Hence the count of
complete assignments is the product of the enumerated component
counts. Check each component counter for signed integer overflow
and multiply using arbitrary precision. This avoids enumerating
the final Cartesian product when its bag is too large. A timed
out or overflowing component supplies no length. The evaluator
uses neither optional-degree formulas nor engine cardinalities.

HDT subject and object IDs agree in the shared dictionary range
only. Map each object-only ID to the sum of the subject-domain
size and that ID. A subject-only value cannot probe the object
position and an object-only value cannot probe the subject
position. Zero denotes unbound. An unknown constant produces
no match. The [serializer](factor_hdt/OptionalReference.java)
converts the final count into a single canonical `xsd:integer`
binding. Complete SELECT bags retain all unbound cells, RDF
term identities and duplicates. Above 100,000 rows or 32 MiB
the reference discards the bag and records the applicable cap.
No prefix becomes an answer.

## Graph mapping and independence

Use the [published HDT](https://zenodo.org/records/13741626)
and the existing private reverse index with the
[recorded hashes](../../results/optional-hdt/schedule.json).
Load the graph with [mapHDT](https://github.com/rdfhdt/hdt-java/blob/v3.0.10/hdt-api/src/main/java/org/rdfhdt/hdt/hdt/HDTManager.java)
and the existing [explicit index reader](jena/HdtIndex.java).
Do not build an index beside the source. Verify the graph and
index checksums, triple count and subject count. Compare file
identity, size and modification time before and after collection.

Apply the same [dictionary mapping](jena/HdtVariant.java)
as the mapped graph's original Jena answers. It replaces 54
object-only IRIs and one language tag and checks both lookup
directions for all 56 affected triples. Replaced source
spellings are hidden and replacement spellings are visible.
Check dictionary round trips for every resolved query constant.
Record how many object constants request either spelling and
how often a returned triple uses a mapped object. Those are
visit counts and can include repeated reads. A query can bind
an affected object even without mentioning it as a constant.

The independent worker receives the original SELECT, the
checked graph and resource settings. It sees no engine plans,
identifiers, outputs or cardinalities. The supervisor uses
earlier receipt metadata only to recover the registered
selection and labels. It scores prior answers after collection
in a separate reduction. The synthetic ARQ executor and this
reference share the HDT library, dictionary view and RDF
serialization. Their evaluation algorithms differ. The native
worker uses its own store, parser and executor.

## Registration and limits

Use all 47 requests from the [syntax census](factor_compressed.md)
in ascending original rank. The [registration](../../results/optional-hdt/schedule.json)
fixes the schedule digest
`ed137813b423a4d4a178fc3975814588814616b8a88890e51574b06184bed24d`.
Its file SHA-256 is
`9b2974ef16b6b600c6210547e81e1eadcc5c4e491f13d9395164ae16ae88ef80`.

* Eleven primary cases have an earlier embedded row count only.
* Seven primary cases previously hit the embedded memory limit.
* Twenty-six controls have matched original typed bags.
* Three controls have matching lengths with unsupported
  blank-node comparisons. They remain cardinality checks.

Start a single read-only JVM, reporting one available processor
and limiting heap to 768 MiB. Native allocations and mapped
files are separate. Allow 90 seconds for readiness, 60 seconds
per query and 5 seconds of supervisor grace. Stop new requests
with 90 seconds left or below 15 GiB plus 96 MiB free. A
transport failure ends the stream and leaves every remaining
assignment explicitly interrupted. Record every status and
materialization cap. Keep raw text, terms, identifiers, answer
bags and logs private. Publish aggregate checks and digests
only. Do not credit an original SELECT completion for a
scalar-only check.

## Synthetic verification

A [generated 5,399-triple graph](factor_hdt_fixture.py) contains
all 512 directed graphs on three labelled vertices on disjoint
domains. Compare outgoing and incoming OPTIONAL, independent
uses of a posting, a two-edge group, a self-loop and a repeated
constraint against complete explicitly constructed bags.
All [3,072 typed bags](../../results/optional-hdt/fixture.json)
matched. A separate ARQ execution matched these and five
additional cases, covering subject-only and object-only ID
separation, language tags, blank nodes, numeric lexical forms,
unbound variables and disconnected products.

One disconnected fixture has
55,340,232,221,128,654,848 assignments. The reference counted
259 component witnesses, preserved the exact scalar and
reported the SELECT row limit. Tight caps separately trigger
byte and row refusals. Nine unsupported expressions decline.
An independent synthetic replacement fixture checks 55 mapped
objects over 56 triples. The hidden IRI contributes zero, its
alias contributes two and a retagged literal is visible.

## Reproduction

Follow the [original graph preparation](README.md) for the
pinned checkout, HDT, private reverse index and Jena tool
directory. Use the compiler and Java 17 release target with
the same checked 32 runtime jars. Retain the original data and
dependency licenses. The fixtures generate a new tiny index
in temporary storage. They need no WDBench graph. Run in a
fresh private output directory.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-hdt
R=bench/results/vldb-wave75
S="$B/factor_hdt_verified.py"
nice -n 10 python3 -B "$B/factor_hdt_fixture.py" "$TOOL" "$OUT/fixture.json"
cmp "$P/fixture.json" "$OUT/fixture.json"
python3 -B "$S" register "$CHECKOUT" "$R" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
python3 -B -m unittest discover -s "$B" -p test_factor_hdt.py
```

Use a dedicated read-only window with `STOP` formatted as
`YYYY-MM-DDTHH:MM:SS` in UTC. Set `WORKERS` to the preceding
private 423-attempt capture and `COMPARISON` to its own
reduced report. The comparison revalidates that capture.

```sh
nice -n 10 python3 -B "$S" capture "$CHECKOUT" "$R" "$OUT/schedule.json" \
  --private "$OUT/private" --hdt "$HDT" --index "$INDEX" --tool "$TOOL" --stop "$STOP"
python3 -B "$S" reduce "$CHECKOUT" "$R" "$OUT/report.json" \
  --private "$OUT/private" --workers "$WORKERS" --comparison "$COMPARISON"
```
