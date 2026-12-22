# Counting empty path witnesses at an external term

A term used only as a predicate is external to the node set just like
an IRI absent from the dataset. A whole-graph dictionary hit cannot
decide this question. Use membership among subjects or objects of the
**active graph**.

The algebra follows [SPARQL 1.1 section 18.4](https://www.w3.org/TR/sparql11-query/#propertyPathPatterns),
in particular [sequence](https://www.w3.org/TR/sparql11-query/#defn_evalPP_seq),
[alternative](https://www.w3.org/TR/sparql11-query/#defn_evalPP_alt)
and the initial application of a positive repetition.
The [SPARQL 1.2 working draft](https://www.w3.org/TR/sparql12-query/#propertyPathPatterns)
uses the helper name `reachableTerms`. Both describe this helper in
prose. We interpret the first application as evaluating the body from
a fixed term to a fresh variable. We show the effect of that choice
explicitly. Compatibility with another engine alone cannot settle it.

```mermaid
flowchart LR
  subgraph Before
    S[Syntax] --> N[Nullable]
    N --> V[Check the domain only for two variables]
    V --> W[Walk from the supplied value]
  end
  subgraph After
    T[Syntax and endpoint kinds] --> P[External multiplicity and possible extra copies]
    P -->|No possible difference| R[Ordinary walk]
    P -->|Identity may differ| G{In active graph?}
    G -->|Yes| R
    G -->|No| C[Emit counted copies of the external identity]
  end
```

## Reproducer

Load the following two triples in N-Triples format.

```ntriples
<urn:a> <urn:p> <urn:b> .
<urn:b> <urn:q> <urn:a> .
```

```sparql
SELECT * WHERE { ?x (<urn:p>*/<urn:q>*)+ <urn:missing> }
```

On revision `6ff39789655a17563705c250f746296676e4a2e4` the nested
form produced one binding, while removing the outer positive repetition
yielded zero. Both orientations exhibited this difference for the
nested form. Reversing the anchored body still leaves a fresh middle
variable.

At the missing end a star can produce the missing identity. At the
other end the second star has **two syntactic variables**. Its identities
range only over graph nodes. Independent evaluation followed by the
sequence join therefore produces nothing. With this body as the first
step of `+` there is no reached term from which the closure can continue.

An alternative implementation might ground each step immediately after
producing its input. The first star can then feed the external term directly
into the second as a new constant. That interpretation predicts one result
on this example. It also distinguishes a nested body from the same sequence
written as two explicit paths connected by a fresh variable.

## Endpoint cases and proof

Fix an external term $m$. Let $M(R)$ denote the number of matches of path
$R$ with one explicit endpoint $m$ and one variable, in either orientation.
Let $B(R)$ count matches with two explicit endpoints equal to $m$.
Let $A(R)$ count witnesses using no graph edges when $m$ is instead made
a graph node. All three quantities count occurrences, including duplicate
empty mappings. The indicator $[x]$ is one for true and zero otherwise.

| Path | $M$ | $B$ | $A$ |
|---|---:|---:|---:|
| Link or negated set | 0 | 0 | 0 |
| Inverse | unchanged | unchanged | unchanged |
| Alternative | sum | sum | sum |
| Sequence $R/S$ | 0 | $M(R)M(S)$ | $A(R)A(S)$ |
| Star or zero-or-one | 1 | 1 | 1 |
| Positive repetition of $R$ | $[M(R)>0]$ | $[M(R)>0]$ | $[A(R)>0]$ |

No edge touches $m$, so any path reaching it must start there and
use only empty witnesses. With two syntactic variables an identity
requires a graph node. This follows for each operator from the
variable-only base, union, join and repetition rules. For a sequence
with one explicit endpoint one of its two operands therefore has no
eligible witness at $m$. With two explicit terms, the fresh middle
variable must equal $m$ and each side has one explicit anchor. Multiply
their witness counts. This also proves the symmetry needed for inverse.

Star and optional each retain the identity once. For positive repetition
the initial body must succeed to a fresh variable. If it does, it can
reach only $m$, which is emitted once. The fixed, equal two-term case of
`+` is defined by membership in that same one-term result. Distinct
endpoints cannot match through $m$. These observations complete the
induction.

Consequently $0\le M\le B\le A$. Even for support alone there are
four possible triples of indicators. On a missing node, a link, one
star, two stars in sequence and three stars in sequence realize
$(0,0,0)$, $(1,1,1)$, $(0,1,1)$ and $(0,0,1)$ respectively. Any summary
answering all three support questions must distinguish those four
cases. This concerns only empty witnesses.

## Execution and limits

The [identity analysis](../crates/triplelight-exec/src/path/endpoint/identity.rs)
computes just the applicable external count $E$ and a bit saying whether
$A>E$. In a sequence a positive product requires both factors to be
positive. Under that condition a strictly larger input gives a strictly
larger product. Under `+` a single external return saturates the count,
even if there were additional graph-only witnesses. Thus neither case
requires evaluating a potentially exponential $A$. For two columns,
all external counts are zero and checking positivity of $A$ suffices.

With $k$ alternative operators, $M\le k+1$ and $B\le (k+1)^2$ by
induction. In particular no product contains another product when
computing an external count. The parser limit of 10,000 operators keeps
that bound below $2^{27}$. Computation takes linear time in path size,
once per general expansion, and stack space proportional to syntax depth.
It does not alter the earlier simple-link dispatch paths. An active-graph
membership probe is required only when identity can change, a concrete
value is supplied and identical endpoints have not been ruled out.
The existing pair cache, budgeted growth and cancellation checks still
apply to surviving copies.

## Regression checks

Run `cargo +1.100.0 test --locked --features server,async --test query
paths::outside:: -- --test-threads=1`. Transplanting just the two
`tests/query/paths` changes onto the earlier revision made **all five**
tests fail. The same command on the corrected evaluator passes. The tests
exercise the public API on in-memory data and on an overlay with named
graphs, including a predicate-only term becoming a subject in another
graph.

| Control | Earlier observation | Expected |
|---|---|---|
| Missing endpoint on the nested positive example | One binding | Empty |
| Inverse of a nullable sequence with one explicit endpoint | One binding | Empty |
| A supplied variable equal to the explicit missing endpoint | One binding | Empty |
| Membership only as a predicate in the default graph | One binding | Empty |
| One guarded arm with 64 surviving alternatives | 65 copies | 64 copies |

A separate limited-memory arm verifies a resource refusal and release
of the reserved memory. These checks address correctness, with no
performance claim.
