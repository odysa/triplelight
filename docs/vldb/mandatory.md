# Empty mandatory joins with at most two shared variables

The two projections of a binary relation can separately admit
the required endpoints while excluding their pair. A disconnected
product or an earlier high-degree join may exhaust the execution
budget before reaching that pair. This experiment spends a bounded
number of successor probes to prove an empty result first.

## Before and after

```mermaid
flowchart TD
    subgraph Before
        A[Disconnected BGP] --> B[Check each shared projection separately]
        B -->|All have support| C[Ordinary evaluation]
        B -->|Missing support| D[Empty BGP]
    end
    subgraph After
        E[One or two shared variables] --> F[Check isolated atoms and common projections]
        F -->|Missing support| D
        F -->|No connecting atom| C
        F -->|Linked| G[Fix x in every connecting atom]
        G --> H{Common y for that x}
        H -->|Present| C
        H -->|Absent| I{Next supported x}
        I -->|Found| G
        I -->|Exhausted| D
        J[Cutoff at any stage] --> C
    end
```

## Entry and work

Set `TL_CRJ_DISJOINT=mandatory` before process startup. Earlier
`1`, `shared`, `minimal`, `loop` and `loop-guards` modes keep
their tests and budgets. The existing dispatch requires a bounded
query with a single unbound seed on the default graph. It skips
pushed object ranges, filters and early selections. A wide-table
plan can take precedence.

The new test admits two to sixteen triple patterns with resolved
constant predicates and resolved constants at fixed endpoints.
Decline equal subject and object slots in any one pattern. Count
variables incident on multiple patterns. Require one or two such
variables. Choose x by descending number of incident atoms with a
constant opposite endpoint, then descending incidence count, then
first occurrence. Name the other shared variable y when present.
Any remaining variable is private to one atom.

Compile the incidence sets as fixed masks on the stack. For each
atom incident on neither shared variable, check that a triple
exists with the given constants. In particular a ground triple
needs exact identity even when the seek returns a greater value.
For each shared variable, consider the sorted projections of all
its incident atoms. Given a lower bound, cycle through these lists
in pattern order. A successor greater than the bound excludes the
skipped interval and raises the bound. A full cycle at the same
value, counting the list that last raised the bound, proves the
least common value. A missing successor proves the common suffix
empty. These are the same prefix and cyclic intersection operations
used for the earlier support checks.

One shared variable needs no further checks. With two variables
and no edge between them, the independent intersections suffice.
Otherwise retain the minimum projected y and consider every
supported x in ascending order. At a particular x, fix that value
in every incident atom connecting x and y, including opposite
directions and repeated occurrences. Intersect all y lists again
from the retained minimum. A success supplies an existence witness.
On failure, advance the x lower bound by one with checked arithmetic.
A rejected maximum ID ends the search. Retaining the last y from
a previous trial would be unsound since a later x may require a
smaller y.

Cap successor operations at 4,096 per eligible BGP. The last paid
operation may establish a result. A required additional operation
returns control to the ordinary evaluator. In particular a late
positive witness and an exhausted allowance can both cost the
full 4,096 seeks before ordinary evaluation begins. A seek is a
logical snapshot operation. The bound does not limit bytes read,
wall time or the number of BGP invocations in a query.

The check allocates no result rows or posting lists. Its fixed
stack state and storage-internal buffers are outside the logical
row-capacity ledger. It borrows the seed without copying or mutating
it. Storage failures propagate. The operator polls cancellation at
each seek and before publishing a result. With
`TRIPLELIGHT_TRACE_PLAN=1`, a separate `mandatory-existence` event records
`mandatory_outcome` as `Empty`, `Witness` or `Cutoff`, together
with seeks, number of shared variables, whether they were linked
and number of conditional trials. Emit this event before ordinary
evaluation, including on a fallback that subsequently fails.
The event counts unbound seeds retained for ordinary execution,
one after a witness or cutoff and zero on proven emptiness.
A cancellation or read error within the check can suppress the
event. A missing event provides no observation of probe work.

## Correctness

Under [basic graph pattern matching](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns),
a solution must satisfy every atom under one consistent assignment.
It therefore supplies a witness for every isolated atom and
every projection. In the linked case its x occurs among the
searched candidates and its y cannot be below the unconditioned
minimum. Every connecting atom contains the assigned pair, so
fixing this x must leave that y in the second intersection.
Consequently exhaustion implies emptiness.

Conversely a surviving pair, or a successful independent
intersection when there is no edge, extends to a full match.
Choose one witnessing triple per atom. A private variable has
no other incidence to constrain that choice. All nonprivate
variables have already been fixed and every constant was checked
by RDF term identity. This argument permits distinct variables to
take the same value and repeated patterns to use the same triple.

Only a proof of emptiness replaces evaluation. A successful
witness leaves multiplicities, unbound cells, pattern order and
all ordinary evaluation choices unchanged. A mandatory BGP in an
[OPTIONAL right operand](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin)
has local scope. An empty right operand can preserve every left
solution. The check leaves all left joins, their conditions and
the independent evaluation of nested right operands in place.

## Adversarial checks

The independent unit oracle enumerates assignments to two endpoint
IDs including the maximum ID for every subset of eight possible
triples over two predicates. Rotate the patterns and repeat at
the exact probe price and one operation below. The separate
4,096-step fixture varies the last operation among absence, a
matching key, a greater successor, a storage error and cancellation.
Fresh-process tests compare ordered native rows and independently
computed typed bags for repeated patterns, duplicate contexts,
unbound cells, incompatible endpoint projections and nested
OPTIONAL scopes.

```sh
cargo test --locked -p triplelight-exec --lib bgp::product
cargo test --locked -p triplelight-exec --lib --features rdf-12 bgp::product
```
