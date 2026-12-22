# Independent path cardinalities on WD2

This experiment addresses the two path families left outside the
[direct graph audit](hdt.md). It counts **all solutions** of each admitted
original `SELECT *`. A positive reachability certificate for one pair, a
`LIMIT` slice and a lower bound from a capped response answer different
questions. They never substitute for an exact count here. A verified count
also cannot promote an incomplete answer to a complete typed bag.

## Boundary between reference and engine

`volume_plan.py` takes the normalized WDBench text, antecedent outcome
classes and independently verified controls. It fixes query order and
physical budgets before opening either graph file. The reference receives
query texts, the mapped numeric HDT and the existing FOQ index. It has no
access to engine storage, traces, answers, benchmark timings or expected
sizes. ARQ handles parsing. Only after the worker has finished does
`volume_comparison.py` read the sizes alongside the previous answers.

```mermaid
flowchart LR
  subgraph Before
    Q[Original WDBench text] --> E[TripleLight trials]
    E --> B[Typed bags, incomplete counts and refusals]
    A[Earlier Jena answers] --> B
  end
  subgraph Added
    Q --> S[ARQ syntax and committed roster]
    S --> F[Alternative branches and component plans]
    F --> W[Exact integer products and endpoint sets]
    H[Read-only mapped HDT and FOQ] --> W
    W --> R[One record per attempt]
  end
  B --> C[Check 24 prior typed controls]
  R --> C
  C -->|All pass| N[Supplementary count ledger]
  C -->|Any mismatch or no result| D[Preserve all records and withhold the ledger]
```

The HDT and labels are the **same derived-55-v1 graph** as the validated
WD2 controls. The independent algorithm shares the source, term mapping
and Java parser with earlier Jena preparations. It uses a separate
evaluator, traversal representation and counting code. Files and query
text are intentionally excluded from public numeric receipts.

## Semantics and reference construction

Use [SPARQL 1.1 section 18.4](https://www.w3.org/TR/sparql11-query/#propertyPathPatterns)
and [the algebra definitions](https://www.w3.org/TR/sparql11-query/#sparqlAlgebra),
including the [sequence translation correction](https://www.w3.org/2013/sparql-errata).
For a relation expression $P$, let $M_P(a,b)$ be the number of solutions
binding its two endpoints to $a,b$ for that particular occurrence. Specify
which endpoints are syntactic constants. This detail determines the
identity domain.

* A directed property contributes 0 or 1 per pair. Inversion exchanges
  endpoints. A fresh predicate variable in a triple contributes one for
  each matching predicate. Repeated predicate variables or predicate
  variables used elsewhere are declined to avoid erasing correlations.
* Ordinary alternatives add multiplicities. A sequence contributes
  $\sum_z M_P(a,z)M_Q(z,b)$ with a fresh variable for each hidden position.
  Distinct intermediate witnesses can generate duplicate projected rows.
* A single `?`, `*` or `+` over a union of forward and inverse links instead
  tests membership in an endpoint set. Compute its support by one expansion,
  reflexive transitive closure or positive transitive closure respectively.
  A self-binding on `+` needs a positive walk. Under `?` or `*`, an
  explicit endpoint binds itself even when absent from the active graph.
  For two variables the identity domain consists of terms used as subjects
  or objects. An earlier join binding an absent term does **not** turn a
  syntactic variable into an explicit constant for this test.

For example, if `a p b`, `a p c` and `a q b` hold, then the alternatives
`a (p|q) ?x` bind `b` twice and `c` once. Endpoint deduplication would
change a downstream multiplication. Wrapping the alternatives in a single
`+` makes endpoint existence the relevant condition.

### Proof for the accepted fragment

1. Rewrite top-level inverse, sequence and alternative recursively. Keep
   fresh intermediate variables until scalar aggregation. Distributivity of
   nonnegative summation and multiplication justifies expanding alternatives
   into a list of branches, including identical ones. No branch or witness is
   merged on equality. Nested repetition bodies outside the stated grammar
   are rejected. Repeated labels inside a closure need only one discovery
   per endpoint.
2. In a branch, constants are fixed. The vertices of the remaining graph
   are the visible and hidden variables. Collect all conditions on the
   same two distinct variables into one oriented bundle. Let $w_{uv}(x,y)$
   be the product of their multiplicities and $u_v(y)$ the product of
   unary conditions against fixed terms and against the same variable.
   A connected component must be a tree after bundling. Deleting an edge
   separates the two sides, so with the parent value fixed the child
   contributes

   $$
   T_{v\mid u}(x)=\sum_y w_{uv}(x,y)\,u_v(y)
                           \prod_{z\in\operatorname{child}(v)}T_{z\mid v}(y).
   $$

   Empty products equal one. The formula holds for a leaf by direct
   enumeration. Inductively the child sides depend only on $y$ and have
   disjoint private variables, so products account for every compatible
   extension once. Enumerating one member of a bundle and testing all the
   others implements the sum, including repeated predicate witnesses.
3. Enumerate the root with a fixed endpoint if available. Otherwise use a
   direct edge and multiply the contributions of both sides. Specialized
   cases handle a ground test, a diagonal or a single unanchored path.
   For free `*` and `?`, count each active identity once, then add the
   number of nonidentity hits for each distinct possible first source.
   A free `+` scans those first sources and includes the source again only
   upon an incoming positive step. The active diagonal may be counted
   directly for a reflexive operator. No eligible root means no answer.
4. Multiply disconnected factors and sum branch counts. The only answer
   accepted is a complete checked signed-64-bit integer. A zero factor can
   short circuit a product. Intermediate overflow, including an overflow
   before such a zero, yields a refusal. Search, discovery, frontier and
   elapsed limits have the same refusal semantics.

### Two-state extension for repeated pairs

The initial registration rejects nested bodies. Two count-only cases have
shapes `(p/q*)+` and `(^p/q)+`. Both admit a particularly small automaton
on the graph. Let $E$ be a complete endpoint state and $I$ the state
between links. Start in $E$ at the seed. A link may be forward or inverse.

| Repeated body | From $E$ | From $I$ |
|---|---|---|
| `p/q` | follow p to $I$ | follow q to $E$ |
| `p/q*` | follow p to $I$ | follow q to $I$ or move freely to $E$ |
| `p*/q` | move freely to $I$ | follow p to $I$ or q to $E$ |

Each excursion $E$ to the next $E$ consumes exactly one word in the body.
Each such word has an excursion. Every excursion consumes at least one
graph edge. Thus exploring each reachable pair (term, state) once and
projecting only $E$ gives the desired endpoint set. For a positive path
include the initial term only on a return transition to $E$. For a star
include it on the appropriate identity domain. A free move cannot create
a spurious empty positive walk because two starred positions are rejected.
Reversing a path reverses the pair, inverts both links and exchanges the
leading and trailing star. Both orientations have the same proof.
For unanchored enumeration the union of both links' possible first sources
is a sufficient superset. A signed queue code distinguishes $I$ from $E$,
so the original queue cap applies jointly to both states. A query can
exhaust its frontier even when the output set alone would fit.

The graph adapter uses one subject code per subject, preserving shared
subject/object IDs. Add the subject count to each object-only code.
A separate range of 65,536 codes names absent explicit terms. The adapter
checks dictionary round trips on bound terms and every iterator hit against
its search. Distinct term codes are not assumed to have numeric or lexical
value semantics.

The worker stores endpoint marks and a segmented queue. A paired body
uses a second, lazily allocated bitmap for interior states. Traversal completes
and its marks are cleared before evaluating weighted child subtrees. Child
queues use an appended region, restored on exit even on rejection. This
allows a stack of materialized endpoint sets with only one active bitmap.
A bounded direct-mapped table stores exact completed subtree sums under
the pair of an interned full signature and incoming term. A signature
includes the anchored bit, oriented edge bundle, complete fixed-term tests
and child signatures. The table compares full keys and writes only
completed sums. A collision evicts, and a timeout leaves only individually
completed subproblems. Reuse across questions and retries is intentional.
There is no wall-clock comparison between questions or against TripleLight.

## Registration and acceptance

All 1,199 normalized queries in `paths` and `c2rpqs` are parsed before
selection. Only single groups of positive path/triple patterns with the
original star projection and no modifiers are accepted. The plan limits
expansion to 64 branches and 32 atoms per branch. The syntax receipt
retains refusal reasons for the rest.

| Stage | Source | Slots | Budget per slot |
|---|---|---:|---:|
| Control | 12 prior Jena typed successes per family | 24 | 4 s |
| Primary focus | Earlier incomplete embedded counts | 306 | 4 s |
| Repeat | Only primary time, search, visit or discovery refusals | At most 330 | 20 s |
| Secondary | Earlier failures with no embedded count | 151 | 4 s |

Controls come from stable round-robin samples of root modes, closure,
alternative, component and zero-size strata. The focus is 196 path and 110
C2RPQ cases. The secondary panel is 56 path and 95 C2RPQ cases.
The first 330 slots have a cumulative deadline of 1,360 seconds after
worker setup. Repeats use the remaining time through 1,450 seconds and
secondary uses the remainder through 1,550 seconds. A window expiry is
recorded on each unstarted slot. The process ceiling is 1,650 seconds.
Allow separate time for checksum passes, JVM startup and shutdown.

A single Java worker uses one processor and a 768 MiB heap. Each attempted
query has ceilings of 20 million searches, 150 million visited hits and
150 million discoveries. The live queue holds at most $2^{26}$ integer
codes (256 MiB) and the cache has $2^{21}$ key/value pairs (32 MiB raw
arrays). The one or two bitmaps, query structures and other JVM objects consume
additional heap. File mappings and resident pages are outside the heap.
These are limits, not measurements of peak resident set size.

A complete output must contain the expected graph header, exact phase and
query order including every retry, all metric fields and an end marker.
Only count records can carry values. First attempts and retries retain
individual statuses. An exact control requires that the original typed
embedded answer against Jena is verified and its row count reproduced. The
separate [typed packet](../../../bench/results/wd-cardinality-paths/tiny/README.md)
tests semantics on tiny graphs. Neither check proves arbitrary unobserved
rows on the billion-triple graph.
