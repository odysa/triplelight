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

## Results on the mapped graph

The independent source worker completed all 47 counts. Every
one of the [423 earlier native COUNT results](../../results/optional-hdt/report.json)
matches its reference, across all nine settings. The benchmark
questions were SELECT * queries. The comparison counts answers
to their scalar mirrors separately and adds **no** original
SELECT completions for an oversized bag.

| Prior evidence | Queries | Independent scalar | Complete SELECT bag | SELECT over 100,000 rows | Native COUNT matches |
|---|---:|---:|---:|---:|---:|
| Matched typed bags | 26 | 26 | 26 | 0 | 234 |
| Blank-node length controls | 3 | 3 | 3 | 0 | 27 |
| Native lengths only | 11 | 11 | 0 | 11 | 99 |
| Earlier memory refusals | 7 | 7 | 0 | 7 | 63 |

All 26 comparable typed bags matched the prior Jena answers.
The three complete bags containing blank nodes retain only
length credit. All eleven previously native-only lengths matched.
There were no missing, malformed, timed out, unsupported or
overflowing independent counts. All 47 fit in unsigned 64 bits.

The [component audit](../../results/optional-hdt/products.json)
found that the seven earlier memory refusals each have two
disjoint components. Their counts sum to 744,927,942,087
SELECT occurrences from 82,508,043 independently enumerated
component occurrences. The ratio of those sums is 9,028.55.
It describes output expansion. No speedup, peak memory
ratio or total work ratio follows from it. For one query both component counts fit the 100,000-row
limit while the product exceeds it. For the other six, at
least one component already exceeds that limit.

The [output audit](../../results/optional-hdt/bounds.json)
also excludes each of those seven under the 32 MiB JSON limit
and under a conditional one-buffer 1 GiB model described below.
Summing separately across the seven outputs gives at least
71,049,297,674,964 bytes of uncompressed JSON and a modeled
41,803,600,394,216 bytes for whole fixed-width row buffers.
The sums cover separate outputs with independent budgets. Of the eleven native-length cases, three exceed
the relaxed JSON limit as well as the row limit. The remaining
eight are excluded by rows alone under these tests.

### Required and optional bindings

In the [29 complete bags](../../results/optional-hdt/summary.json)
the verifier inspected all 122,293 rows. All contained every
mandatory variable. Each of these 29 queries has one distinct
mandatory variable. Of 486,781 optional-only slots, 272,581
contained a term and 214,200 were unbound. In total 67,646
rows lacked at least one optional value. The byte floor uses
only mandatory names. For the 18 oversized results, mandatory
presence follows from the accepted algebra. The verifier did
not materialize their full rows to measure optional presence.

### Mapping controls and observed exposure

The run applied the full `derived-55-v1` dictionary view to
the published HDT. At startup [HdtVariant](jena/HdtVariant.java)
checked 55 object-only replacements, their uniqueness, absence
of alias collisions in every dictionary role and 56 distinct
reverse-index triples against the forward index. These startup
checks are separate from query observations. Across the 47
queries no object constant requested a hidden spelling or
replacement spelling, and none of the 119,934,079 returned
search hits used a mapped object. The 36,716,605 searches
include estimates used for ordering. A repeated hit counts
each time it is visited. Internal reads inside an index and
startup verification are outside the visit counter.

Thus the mapping was active and these query visits never
encountered a changed object. This observation concerns
these queries and this traversal. It does not establish
equivalence of the original and derived graphs. The separate
generated replacement test exercises both hidden and visible
values.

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

### Reproduce the independent answer and limit checks

Follow the [query and graph preparation](README.md) for the
[pinned WDBench checkout](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab),
the [published HDT](https://zenodo.org/records/13741626) and
the [Jena runtime](README.md#independent-answers-from-apache-jena).
Keep the 32 locked runtime jars under `$TOOL/lib`. If the
private reverse index is missing, create it once in an empty
directory on a filesystem with sufficient scratch space.

```sh
python3 -B "$B/hdt.py" "$HDT" "$INDEX" --tool "$TOOL" --heap-mb 1536 \
  --chunk-kib 65536 --build-timeout 21600
```

Retain the index and receipt together. The registration
pins the HDT SHA-256 and published MD5, the reverse index
SHA-256 and the [mapping](variant.json) SHA-256. Collection
requires 1,253,567,798 triples and 92,498,623 subjects. The
recorded run used OpenJDK 21.0.1.

Use a dedicated read-only window with `STOP` formatted as
`YYYY-MM-DDTHH:MM:SS` in UTC. The following commands after
registration need no TripleLight binary or historical private
worker files. They use the checked-in receipt summaries to
identify the query set and score prior controls.

```sh
nice -n 10 python3 -B "$S" capture "$CHECKOUT" "$R" "$OUT/schedule.json" \
  --private "$OUT/private" --hdt "$HDT" --index "$INDEX" --tool "$TOOL" --stop "$STOP"
python3 -B "$B/factor_hdt_summary.py" "$CHECKOUT" "$R" "$OUT/private" "$OUT/summary.json"
cmp "$P/summary.json" "$OUT/summary.json"
python3 -B -m unittest discover -s "$B" -p 'test_factor_hdt*.py'
```

The [standalone summary](factor_hdt_summary.py) includes the
product and bound tables, the required-binding audit and the
original controls. It omits compiler hashes and process-specific
metadata. Its `outcomes` digest commits to the registered
order, query digests, statuses, canonical typed scalar digests,
bag decisions and available typed bag digests. It excludes
blank-node labels and traversal counters. For this run that
digest is
`b5fa165d8a7c67be85204dc8978efb2d8915224a97c78e3fa4d874a849f8ed0d`.
The full summary also includes the visit and search counts.
Report a different status or count explicitly if a replay
cannot complete in its window.

### Compare the nine native controls separately

To compare all 423 native trials, follow the
[previous replay](factor_compressed_verified.md). Set
`WORKERS` to its private capture and `COMPARISON` to the
matching aggregate produced from that capture. The checker
replays each worker response and its accounting records.
A new run can change memory samples, archive hashes and
compiler metadata. Compare its grouped outcomes and the
standalone answer digest separately.

```sh
python3 -B "$S" reduce "$CHECKOUT" "$R" "$OUT/report.json" \
  --private "$OUT/private" --workers "$WORKERS" --comparison "$COMPARISON"
```

## Cross-checking Cartesian multiplicity

The [component audit](factor_hdt_products.py) compares the
original text classifier against independently compiled ARQ
components. All seven requests previously refused for memory
have disconnected components. The remaining forty are
connected. This is a syntax observation on the fixed scope.
It cannot by itself identify the cause of a memory refusal.

For each successful connected evaluation, the number of
complete component witnesses equals the answer length. For
two components with respective sizes a and b, the reference
reports S = a+b complete component witnesses and the output
count P = ab. Thus S²−4P must be a nonnegative exact square,
the square root must have the same parity as S and both
recovered component sizes must be nonnegative integers.
Reconstruct them privately and check both identities.
No individual cardinalities enter the public comparison.

The sum and product come from the same reference execution.
The arithmetic check can detect inconsistent counters. It
cannot detect every mistaken enumeration. Independent support
for the counts comes from evaluating the pinned graph under
the separate access and mapping rules above. The aggregate
classification compares the full product and the larger
component against the same 100,000-row limit as the earlier
SELECT receipts. Fitting the row limit alone says nothing
about fitting the byte or memory limit.

After reducing the reference, regenerate this aggregate from
the same private archive without reopening the graph. The two
separate tables record the digest of `report.json`. Their
content apart from that link is also in `summary.json`.

```sh
python3 -B "$B/factor_hdt_products.py" "$CHECKOUT" "$R" "$OUT/private" \
  "$OUT/report.json" "$OUT/products.json"
python3 -B -m unittest discover -s "$B" -p test_factor_hdt_products.py
```

## Limits on a complete SELECT

The [output audit](factor_hdt_bounds.py) uses the independent
multiplicity N and the original SELECT * syntax. Separate three
questions.

1. Would N exceed the protocol's 100,000 rows?
2. Must its uncompressed JSON exceed 32 MiB even under a
   deliberately relaxed syntax?
3. Would one full fixed-width ID-row buffer exceed the 1 GiB
   query budget under this executor's pricing convention?

Every successful mandatory triple binds its variables. No
accepted optional group can remove those bindings. Check
this invariant on the complete bags as well. For the second
question write M for the **distinct** mandatory variable names,
without the question mark. They are all of the form x followed
by ASCII digits. In the [SPARQL 1.1 JSON bindings array](https://www.w3.org/TR/sparql11-results-json/),
relax each term to the shortest type tag and an empty string
value. Its fields still need at least the 25 UTF-8 bytes in
`{"type":"uri","value":""}`. The relaxation need not denote
a valid IRI. Use two more quotes around each variable name,
a colon, commas between members and braces around each row.
Include the array brackets and comma separators between rows.
For N > 0 the resulting byte floor is

```text
1 + N × (2 + sum over v in M of (29 + length(v)))
```

An empty array needs two bytes. This omits other fields, the
result header, optional-only bindings, escapes and whitespace.
It is a lower bound on UTF-8 JSON before any HTTP compression.
It says nothing about the size of another result format.

The third question prices the full projected width, including
slots for unbound variables. Under [Row and row_bytes](../../../crates/triplelight-exec/src/lib.rs)
that costs N × (24 + 8 × projected width) bytes on this
64-bit target. This is conditional on materializing one such
buffer. A streaming consumer can avoid it. Neither test
identifies which allocation caused a particular refusal.
A result classified `no_exclusion` may still exceed another
limit or require more space than the relaxed tests predict.

```sh
python3 -B "$B/factor_hdt_bounds.py" "$CHECKOUT" "$R" "$OUT/private" \
  "$OUT/report.json" "$OUT/bounds.json"
python3 -B -m unittest discover -s "$B" -p test_factor_hdt_bounds.py
```
