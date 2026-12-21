# Independent solution counts from the mapped HDT

The [initial ledger](README.md) preserves every worker and HTTP outcome. The
question here is narrower. Can a separate computation confirm the **number**
of solutions when an engine refuses to deliver the result? A matching count
cannot certify variables, RDF terms, multiplicities of particular rows,
blank-node identity, order, response completeness or completion time.

## Scope and isolation

`plan.py` reads the pinned query corpus and the frozen audit ledger. The
[registration](../../../bench/results/wd-cardinality-hdt/registration.json)
lists every case, syntax classification, original count-only cohort, residual
case and control before data access. The two Java processes take original
normalized `SELECT *` texts, graph handles and mapping parameters only. They
receive no explanations, rows, elapsed times, result sizes, worker traces,
TripleLight store or TripleLight code. The old observations enter again in
`comparison.py` after acquisition. This is validation of a **selected** set of
observations. It is neither a fresh random sample nor a time comparison.

```mermaid
flowchart LR
  subgraph Before
    T[Worker and HTTP archives] --> L[Typed and count ledger]
    J[Earlier Jena rows and thresholds] --> L
  end
  subgraph Added
    Q[Normalized original SELECT] --> P[ARQ syntax and frozen plan]
    P --> S[Subject scan]
    P --> R[Bounded residual evaluation]
    H[Mapped HDT and checked FOQ] --> S
    H --> R
    S --> V[Numeric receipts and duplicate checks]
    R --> V
  end
  V --> A[Supplementary cardinality audit]
  L --> A
```

The [existing dependency registration](../../../bench/results/wdbench-hdt-tail/registration.json)
pins all 32 jar digests. This audit pins that registration, the Java sources,
query bytes and order, and the [graph mapping](../../../bench/vldb/wdbench/variant.json).
The [HDT](https://doi.org/10.5281/zenodo.13741626) and existing reverse index
must pass byte identity checks. The read-only dictionary view checks all 55
object-only aliases, absence of new term collisions and the 56 corresponding
reverse hits against forward lookups. Variables may still bind to literals
and blank nodes. Unknown URI constants give no matches. Any other constant
kind is refused. The check shares a parser, a library and a mapping with the
earlier Jena audits, so it supplies a second computation relative to
TripleLight with **correlated** reference-side risks.

## Subject scan

Use the [SPARQL 1.1 graph pattern semantics](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra).
For a nonempty required basic graph pattern, group atoms by their subject.
Each trailing `OPTIONAL` must have one subject also present in the required
part. Neither the predicate nor a noncenter object variable may be reused in
another position anywhere. A diagonal `?s p ?s` tests subject–object identity.
Repeated identical triples within a basic graph pattern can be removed. Once
the assignment is fixed, each repeated copy matches the same unique RDF
triple. Distinct leaf variables, even under the same predicate, keep their
full product of choices.

For a center value `s`, let `d_a(s)` count triples satisfying the predicate,
object and diagonal constraints of atom `a` at this subject. A variable
center ranges over active subjects. A fixed center contributes only at its
own subject. The component count is

```text
sum_s  product_{required a} d_a(s)
       × product_{optional groups G} max(1, product_{a in G} d_a(s)).
```

Every compatible choice in a required atom is independent once the center is
fixed. Optional success contributes all compatible tuples, and failure
retains exactly the incoming mapping. Fresh leaves justify multiplication
even if different leaves bind to the same term. Disconnected centers share
no variables, so their sums multiply. A zero product is an exact empty bag.

[SubjectSweep](../../../bench/vldb/crj/reference/sizes/SubjectSweep.java)
makes one full numeric SPO pass for all selected stars. It checks strict
order, complete consecutive subject IDs, active object and predicate sets,
and the exact graph size. Only the dictionary's shared prefix permits
numeric subject–object equality. The scan keeps one mutable counter per
distinct filter, resets only touched counters and evaluates a component
only when its chosen required counter is positive. Skipping a component
with a zero factor cannot change its sum. Counter zero is reserved for
missing constants. The sums and products widen to arbitrary precision on
overflow. The registered graph bounds each individual degree by the total
number of triples.

## Residual interpreter

[BindingCount](../../../bench/vldb/crj/reference/sizes/BindingCount.java)
accepts a required basic graph pattern followed by flat, nonempty optional
basic graph patterns. All predicates must be fixed. It orders atoms inside
each block by binding overlap and iterator estimates. Only enumerated
compatible hits earn multiplicity. Each HDT search checks fixed positions,
ID bounds and repeated-variable equality. Shared IDs and subject-only IDs
stay unchanged. Object-only IDs are offset by the subject count. Zero is
unbound. A bound subject-only ID cannot be reused as an object, and the
dual restriction holds for an object-only ID used as a subject.

For state `(i, μ)`, the empty suffix contributes one. Otherwise sum the
suffix count over compatible hits of atom `i`. At the first atom of an
optional group, if this sum is zero, evaluate the suffix after that group
once with the original mapping `μ`. Every succeeding group is optional, so
every successful complete match of this group would yield at least one
final mapping. Zero therefore detects exactly a failed group. This argument
would fail with a later required join or rejecting filter. The syntax guard
excludes those forms. A later group can use variables left unbound by a
failed group.

Two exact shortcuts reduce enumeration.

* If no newly bound value survives this atom, every compatible hit has the
  same suffix count. Multiply it by the number of hits after all equality
  checks.
* At the same program position, two incoming mappings that agree on every
  previous variable occurring from this position onward induce identical
  suffixes. This follows by induction on the remaining atoms, including
  fallback jumps. An unbound value must compare differently from every ID.
  The cache is per position, uses at most two live variables and compares
  the **entire** tuple before returning any completed count. A collision
  only evicts an entry. Wider separators run without this cache.

The residual evaluator refuses more than 32 atoms, signed 64-bit overflow,
and budget exhaustion. Per case it checks 20 seconds, 20 million HDT
searches and 150 million consumed hits. The time guard is cooperative with
a final check. Iterator setup and the cost of library-internal scans are
not captured by the hit counter. Java uses one active processor, serial GC
and a 768 MiB heap. Memory mappings, native allocations, file cache and
compilation are outside that heap bound. The full scan and residual JVM
have separate 600 s and 1,200 s wall limits. A missing end record,
unparseable value, worker failure or interrupted stage invalidates the
corresponding capture. A refused query supplies no count.

## Audit

The [protocol and replay commands](../../../bench/results/wd-cardinality-hdt/README.md)
include the small explicit bag enumerator and failures. The comparison keeps
each full scan result even when the archive carries no size, records every
disagreement, checks overlapping methods, and passes only representable
sizes to the historical worker ledger. A conflict fails the check. None of
these outcomes changes the original completion denominator.
