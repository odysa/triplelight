# Proving emptiness from a mandatory self-loop

Expanding independent factors of a basic graph pattern can
exhaust a row buffer before reaching an empty part. A repeated
variable in the subject and object positions gives a useful
test even if other variables are shared.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[Mandatory patterns] --> B{Simple star or projected support}
        B -->|Repeated endpoint| C[Ordinary planner]
        C --> D[Expand and test equality]
    end
    subgraph After
        E[Mandatory patterns] --> F[Choose shortest loop predicate]
        F --> G{Scan and batch limits}
        G -->|Decline| C
        G -->|Admit| H[One sorted PSO stream]
        H --> I[Only literal term ID equality]
        I --> J{Companion projections}
        J -->|Candidate or cutoff| C
        J -->|No possible key| K[Empty BGP]
        H -->|No self-loop| K
    end
```

## Relation to the existing seed rule

The [bounded seed selection](../../crates/triplelight-exec/src/bgp/nested/seed/order.rs)
already checks for a diagonal under `TL_PACKED_ORDER` when a
different unary variable starts the plan and an estimated product
would exceed capacity. It stops at the first self-loop. The new
entry runs before choosing the first pattern, also covers a loop
on the selected variable and can disprove a join even when literal
self-loops exist. It reserves the batch and seed, then checks the
reported capacities. Leave the earlier seed policy unset for
isolated comparisons. Enabling both can pay twice for a scan
when the new rule declines before the older one runs.

## Rule

Enable `TL_CRJ_DISJOINT=loop` to test for a mandatory
self-loop in the shortest applicable predicate slice.
Enable `TL_CRJ_DISJOINT=loop-guards` for the same test plus
fixed-predicate companions. The default and the earlier
`1`, `shared` and `minimal` semantics stay unchanged.
The control tries one predicate even when other diagonal
patterns might give a stronger proof.

Use the ordinary bounded BGP entry with a single unbound
seed on the default graph, two through sixteen patterns, no
pushed range, no early selection and no filters. Only a triple
pattern whose two endpoints are the same variable and whose
predicate is a resolved constant can drive the scan. Count
the applicable predicate slices and choose the first minimum.
For each matching subject and object ID, examine companion
atoms in pattern order. Ignore other self-loops, unrelated
atoms and unresolved or variable predicates. A fixed opposite
endpoint yields a two-key SPO or POS test. A variable opposite
endpoint yields a one-key PSO or POS test even if it occurs
elsewhere. Each is a relaxation of the full join. Earlier
shared-support tests and companion projections use the same
prefix and exact-binding semantics.

Under [basic graph pattern matching](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns)
a solution assigning the root to x must contain the triple
(x,p,x) in its active graph. It must also have x in each
companion projection. The sorted PSO stream enumerates the
first necessary set by RDF term identity. A variable shared
between companions may require additional equalities. Discarding
such equalities can add candidates but cannot remove a solution.

At a candidate x, let y be the least projected key no smaller
than x for one companion. If no such key exists then every
remaining loop fails this atom. If y exceeds x, every key
in the half-open interval [x,y) fails. Carry one lower bound
to omit those tests on later loops. No arithmetic successor is
required, including at the largest term ID. If every guard
matches, stop and leave the seed, pattern order, ordinary
join and all multiplicities intact. A failed guard can
certify only its excluded interval. An exhausted stream of
rejected loops or a missing final successor certifies an
empty BGP. This is local to the graph pattern. An empty
OPTIONAL right side still leaves the left solution.

## Work and refusal

For n patterns and t triples in the chosen predicate, perform
at most n prefix counts, one sequential stream of at most t
triples and at most 4,096 companion seeks. Reject t above
2²⁴ before opening the stream. A candidate reaching the
seek limit remains undecided unless the final paid seek
settles it or no further guard is needed. The maximum work
can be wasted before a fallback, for example when the only
candidate is last. The bounds exclude discarded ordinary
plans and do not translate into physical reads or elapsed
seconds. A sparse equality set can coexist with large subject
and object projections, making point tests on every member
expensive.

The reservation covers the flat seed and one 4,096-row
batch of three term IDs. Storage controls the batch format
and allocation. If a returned batch has more vector capacity,
check the growing charge before consuming its contents.
Release the charge on exhaustion, an inconclusive answer, a
refusal, failure or interruption. The ledger excludes prior
row buffers, scanner internals, index caches, transient
backend allocation before the capacity check, stack state,
trace and serialization. Query peak and process RSS have
different scopes. A straight prefix count is a logical
operation, even if a particular backend spends more work on it.

Read errors propagate. A short scan without an independent
terminal proof or inconsistent batch widths fail the query.
Check cancellation before publishing any answer. With
`TRIPLELIGHT_TRACE_PLAN=1`, the completed BGP trace includes
predicate counts, selected length, loaded and examined rows,
literal loop hits, excluded hits skipped by the bound, seeks,
peak charge and outcome. A later failing fallback can prevent
a completed BGP trace. Such a missing measurement carries no
zero-work implication.
