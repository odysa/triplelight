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

## Original SELECT assignments

Use `f83f9305fa48ba67a707c5ad04e82cb87aca7475` for all native invocations.
The [registration](mandatory_panel.py) fixes membership before
attempting the new guard on the research graph. Use the original
2,658 queries and preserve the two earlier meeting runs. Of the 752
queries whose earlier executions both exhausted query memory,
the [subject-scan reference](output_limits/subject.md) still had
154 unresolved and eight ordinary cases within the row limit.
Freeze this historical stage even when later references become
available.

Apply only syntactic admission to the mandatory body of every
original `multiple_bgps` and `opts` SELECT. A later OPTIONAL can
contain other graph patterns. The original SELECT is unchanged,
including its projection, and the timing caps apply to the entire
query. Neither this selection nor any reference answer is visible
to the native operator.

| Frozen cohort | One shared variable | Two separate | Two linked | Total |
|---|---:|---:|---:|---:|
| Unknown, no positive floor | 24 | 4 | 20 | 48 |
| Unknown, positive native floor | 29 | 4 | 0 | 33 |
| Prior refusal, known empty | 0 | 1 | 0 | 1 |
| Earlier complete positive bag | 141 | 0 | 21 | 162 |
| Earlier complete empty bag | 22 | 1 | 1 | 24 |
| All | 216 | 10 | 42 | 268 |

All 81 unknowns lie inside the separate 220-assignment HDT
reference registration, with its digest in the new schedule.
An earlier native lower bound above zero would rule out mandatory
emptiness if sound, so retain those 33 as adverse controls.
Never take the lower bound as an independently confirmed answer.
The remaining 48 are opportunities to test, with no assumption
that any is actually empty or that its plan reaches this check.
One independently empty original SELECT tests recovery after a
historical refusal. The 186 controls each completed with the
reference bag in all four earlier full runs. They expose wasted
probes, new refusals and any loss of a previously correct answer.
The archived agreement and syntax conditions determine all
assignments before the new panel runs.

### Capture rules

Run two primary arms on all 268, first setting no disjoint
control and then setting only `TL_CRJ_DISJOINT=mandatory`, with
the arm order reversed on the other rank stride. Keep the existing
[schedule](../../bench/vldb/wdbench/factor_verified.py) over the
pinned checkout order. Register a separate 268-attempt
`TL_CRJ_DISJOINT=minimal` arm and start it only if all 536 primary
assignments were attempted and neither resource guard has fired.
The supplemental arm is later in time. Never pool its status
denominator with the primary pair.

Use a fresh embedded ID process per attempt, one Rayon thread
and one supervisor worker. File cache remains shared between
processes. Run one job at a time against the same read-only
four-order derived snapshot with 1,253,567,798 triples. Check the
manifest, query and worker identities under the
[existing capture protocol](../../bench/vldb/wdbench/factor_compressed_trials.py).
Use 1,024 MiB of query memory, 64 MiB of cache, a 100,000-row
and 32 MiB result cap, 60 seconds for startup, three seconds
for the query and two seconds for transport grace. Preserve a
15 GiB free-space floor plus 64 MiB of supervisor scratch and
stop issuing new work 90 seconds before the cutoff. The short
query budget and host differ from the earlier meetings. Preserve
unstarted assignments, late replies, storage errors, refusals
and aborted processes. Do not compare elapsed times from this
shared machine.

### Scoring

The [reviewer](mandatory_review.py) requires complete projected
columns, bound mandatory positions, valid typed cells and agreement
on the unordered bag with multiplicities. Keep an answer with an
unsupported blank node separate. An independent zero suffices to
reconstruct the complete typed signature because a bag of zero
rows contains only the projected names, which were
[independently checked](output_limits/columns.py). A positive
exact length verifies size only. Independent references arriving
after registration are a separate comparison. They leave the
frozen assignment, earlier open statuses and native records
unchanged.

Count all completed existence checks per SELECT, including those
before a later failure. Distinguish an empty BGP from an empty
final bag, including when a nested right side has no matches.
Report unsuccessful checks on the positive controls and keep
the probe cost of witnesses and cutoffs. Compare query
reservations, flat rows and materialized rows on pairs whose
replies both match the independent typed answer. Report every
status transition, including remaining failures. Memory ledgers
and sampled process peaks have different scopes. RSS and physical
footprint samples include the executable and file mappings.
Sampling can miss peaks and is unavailable after some abrupt
exits. A missing counter carries no zero-work implication.

## Generated reference controls

The [fixture](mandatory_fixture.py) fixes fourteen triples and
twenty original SELECTs with hand-derived bags. The first draft
used the short namespace `urn:`. All twenty queries returned
errors under each of four pinned ARQ 4.3.2 in-memory settings.
The [draft record](../../bench/results/wd-mandatory/reference-draft.json)
preserves those failures. Replacing only the namespace with
`https://example.org/` gives a portable
[base record](../../bench/results/wd-mandatory/reference-base.json).
All nested OPTIONAL cases now match each hand-derived bag,
including a right operand sharing a variable only with the outer
scope. All four evaluators disagree with one probe of literal
identity.

The [extended controls](../../bench/results/wd-mandatory/reference-extended.json)
keep the twenty cases and add four probes to understand this
difference. One resource has the literal `"01"^^xsd:integer`.
A different resource has `"1"^^xsd:integer`. A separate guard
selects only the former resource. All four evaluators reproduce
the two spellings when projecting the literal. All four also
return the guarded resource for a fixed object equal to the
second spelling, regardless of atom order.

[Literal term equality](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal)
requires identical lexical forms as well as matching datatype
and language. Under [BGP matching](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns)
these two spellings remain distinct. The expected result for
the fixed second spelling is therefore empty. The
[sameTerm filter](https://www.w3.org/TR/sparql11-query/#func-sameTerm)
also expects no match. Numeric comparison expects one match.

| In-memory ARQ mode | Base agreements out of 20 | Extended out of 24 | Fixed second spelling | sameTerm | Numeric comparison |
|---|---:|---:|---:|---:|---:|
| Default | 19 | 21 | 1 | 1 | 1 |
| Optimizer disabled | 19 | 22 | 1 | 0 | 1 |
| Index join strategy disabled | 19 | 21 | 1 | 1 | 1 |
| Reference evaluation | 19 | 22 | 1 | 0 | 1 |
| Hand-derived target | 20 | 24 | 0 | 0 | 1 |

Use the hand-derived term identities for native scoring, keeping
every external nonmatch. This is a result on the pinned memory
model only. It cannot diagnose any particular HDT query. The
2,658 pinned SELECT texts contain no quoted literals or explicit
datatype markers. That syntax observation is separate from the
types of data returned in their bindings.

## Reproduction

Follow the [worker build recipe](diagonal.md) at the mandatory
worker revision above. Return to this artifact revision for the
commands below. Supply the pinned Jena dependency directory as
`TOOL` and use a fresh output root. Keep individual query text,
answers and execution traces in private storage. Generated
examples use no benchmark graph or query records.

```sh
P=bench/results/wd-mandatory
python3 -B -m unittest docs.vldb.test_diagonal_selection docs.vldb.test_mandatory
for sample in draft base extended
do
    python3 -B -m docs.vldb.mandatory_fixture "$OUT/arq-$sample" \
        "$OUT/reference-$sample.json" --tool "$TOOL" --sample "$sample"
    cmp "$P/reference-$sample.json" "$OUT/reference-$sample.json"
done
python3 -B -m docs.vldb.mandatory_panel register "$CHECKOUT" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
for run in first second
do
    python3 -B -m docs.vldb.mandatory_fixture "$OUT/$run" "$OUT/$run.json" \
        --loader "$LOADER" --worker "$WORKER"
done
```

Run each of the three policies on all 24 generated cases twice.
Compare the typed transcript including route, work and peak
query reservations, excluding process samples. The original
panel requires a separate read-only store window. Set `STOP`
in UTC with format `YYYY-MM-DDTHH:MM:SS`.

```sh
nice -n 10 python3 -B -m docs.vldb.mandatory_panel capture \
    "$CHECKOUT" "$OUT/schedule.json" --private "$OUT/private" \
    --store "$STORE" --worker "$WORKER" --stop "$STOP"
python3 -B -m docs.vldb.mandatory_review "$CHECKOUT" "$OUT/private" "$OUT/report.json"
```
