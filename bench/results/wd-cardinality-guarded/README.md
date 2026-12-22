# Conditional check for one guarded product

This optional reference targets `multiple_bgps/285`, a remaining
gap in a separately selected panel of product controls. The
[220-question separator trial](../wd-cardinality-separators/README.md)
already includes this original SELECT. If either earlier arm returns
a scalar, this fallback is disabled. Preserve both arms, all limits,
the observed-work stratum and all earlier denominators regardless
of the outcome.

The [registration](registration.json) fixes the source identity and
the two independent syntax checks. It depends on the separator
registration, the [four incoming and frequency controls](../wd-cardinality-pairs/README.md),
and their original direct graph and Java dependency pins. Its results
must remain separate from both rosters.

```mermaid
flowchart LR
  subgraph Earlier
    X["Original SELECT"] --> A["Unsplit"]
    X --> B["Split"]
  end
  subgraph Conditional
    A --> C{"Both missing under registered limits?"}
    B --> C
    C -->|no| D["Stop before any graph access"]
    C -->|yes| E["Recheck input, role mapping and graph digests"]
    E --> F["Read fixed subject and predicate"]
    F --> G["Full strict SPO scan and exact membership"]
    G --> H["Product and separate receipt"]
  end
```

## Formula

The permitted shape has three mandatory triples with distinct
variables $s,x,u,y$ and distinct fixed IRIs $P,Q,A$. In written
order they are $(s,P,x)$, $(u,Q,y)$ and $(A,P,x)$. The external
[parser](../../../bench/vldb/crj/reference/guarded/GuardedCount.java)
checks roles and identity relationships after the
[original ARQ syntax pass](../../../bench/vldb/crj/reference/sizes/SizeShape.java).
The Python check independently compares the full incidence pattern.
We do not publish the original query text.

On the fixed RDF set graph define $B=\{x:(A,P,x)\in G\}$. The
cardinality of the full solution bag is

$$
|\{(s,x):(s,P,x)\in G,\ x\in B\}|
\cdot |\{(u,y):(u,Q,y)\in G\}|.
$$

Each accepted $(s,x)$ has exactly one anchor triple for that $x$.
The other triple introduces distinct variables, so every such pair
combines with every occurrence of the other predicate. Values of the
different variables may coincide. This decomposition implements
[SPARQL BGP matching](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns).
Shared variables use [RDF term identity](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal).
For example lexical integer forms `"01"` and `"1"` in the same
datatype can have equal numeric values and distinct term identities.

Use one exact fixed-subject and fixed-predicate HDT lookup to seal
$B$ in an object-ID bitmap. Test membership only between object codes.
Then [traverse SPO](../../../bench/vldb/crj/reference/pairs/StrictSpo.java)
in strictly increasing numeric order. For every fresh anchor hit
require membership in $B$, and require equality of the two support
sizes. Strict order excludes duplicates in both paths. Check every
domain bound, each active subject and the final triple count. Return
a nonnegative integer product only after all checks. The reported
integer is a bag length, with no individual binding verification
on the billion-triple graph.

## Admission and controls

Only the registered `timeout`, `work` and `plans` outcomes on
**both** arms permit this calculation. The [driver](../../../docs/vldb/cardinality/guarded_trial.py)
first verifies the separator receipt and its complete stream.
A successful number in either arm, a missing stream or an invalid
registration prevents all access to the graph. The fresh census
uses the same `derived-55-v1` alias mapping of 1,253,567,798 triples,
HDT SHA-256 and MD5, reverse FOQ identity, JDK and 32 jar digests.

One Java process uses a 768 MiB heap, one active processor and
serial GC. Its 300 s ceiling includes the anchor lookup and scan.
Compilation, input hashing and prerequisite checks take additional
time. The explicit bitmap payload on the registered graph is
76,470,488 bytes. It includes all words for objects twice and
predicates once, reserving ordinal zero each time. Reject a bitmap
payload above 256 MiB before allocation. The payload excludes JVM
objects, dictionary access and file mappings.

[Seven tiny HDTs](fixtures.json) agreed with explicit enumeration of
all three occurrences and the ARQ 4.3.2 count mirror. They cover
missing constants, an empty seed despite known predicates, repeated
values across roles, typed objects with distinct lexical forms,
language tags and more than 128 active objects. The expected sizes in
fixture order were 12, zero, zero, zero, zero, 12 and 15,600. This
is a narrow shape check. It does not establish general agreement on
literal equality.

## Reproduction

Use the pinned source, Java directory and HDT inputs from the
[direct trial](../wd-cardinality-hdt/README.md) and a completed
separator directory `separators`. Choose fresh directories for each
step. The first three steps require no live WDBench graph. With a
previous scalar the last step intentionally stops before creation
of its work directory.

```sh
p=docs.vldb.cardinality
r=bench/results/wd-cardinality-guarded
python3 -B -m unittest "$p.test_guarded"
python3 -B -m "$p.guarded" "$source" "$tool" "$work/plan" | cmp - "$r/registration.json"
python3 -B -m "$p.guarded_fixture" "$tool" "$work/check" | cmp - "$r/fixtures.json"
python3 -B -m "$p.guarded_trial" "$source" "$tool" "$hdt" "$index" "$separators" "$work/live"
```

An accepted fresh result requires a complete `guarded.out` and
a matching `capture.json`. Call `guarded_trial.counts(directory,
separators)` with both directories as `Path` objects. Keep failed
or incomplete attempts uncredited. When the original scalar exists
use its original verifier and preserve the zero-attempt decision here.
