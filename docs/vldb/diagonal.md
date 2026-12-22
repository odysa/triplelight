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

## Six original SELECTs

The [syntax reader](diagonal_selection.py) inspects all 681
`multiple_bgps` cases on the pinned WDBench checkout. Take every
body with a fixed-predicate atom whose subject and object are
the same variable. Six cases qualify. Independent ARQ inspection
of [projected and required variables](output_limits/README.md)
covers every projected variable in this cohort. The syntax test
does not inspect row counts or native behavior. This cohort was
chosen after observing one memory refusal with a separately
verified zero. It is a targeted diagnostic.

### Registered comparisons

Use `02309a293e3cb770042326ea66431a370a9707e8` for all attempts.
The [schedule](../../bench/results/wd-diagonal/schedule.json)
has 24 entries. Retain the six cases in native query file order.
Take ranks modulo four and process one residue at a time. For each
residue, rotate the following arms left by that residue. Finish
every case in an arm before starting the next one.

| Arm | Behavior |
|---|---|
| Off | Existing unconfigured executor |
| Minimal | Earlier cross-seed projection guard |
| Loop | One diagonal stream |
| Loop with companions | Same stream with necessary projected supports |

Keep one fresh embedded ID process per attempt, one Rayon thread,
one supervisor worker and the shared operating-system file cache.
The frozen graph has 1,253,567,798 triples. Pin its four-order
manifest and the binary digest at each start. Use 1,024 MiB for
query accounting, 64 MiB for the cache setting, a 100,000-row
and 32 MiB answer cap, 10 seconds for each query, two seconds of
grace and 60 seconds for process startup. These limits differ from
the historical meetings. Keep 15 GiB of free space plus 64 MiB
of supervisor scratch and stop issuing queries 90 seconds before
the allocated cutoff. Retain all refusals and timeouts. No elapsed
comparison is intended.

### Answer and route checks

Historical [typed evidence](rescore_full.py) supplies three
empty SELECTs. The six-control [independent subject
scan](output_limits/subject.md) supplies one additional zero
and two cardinalities above the delivery cap. A positive length
alone cannot check row identity. For zero, the bag has no rows,
so its column names determine its complete unordered typed
fingerprint. Compute this fingerprint from the independently
verified projected variable set. Confirm that the same derivation
matches all three earlier typed fingerprints. On each delivered
answer check unique JSON member names, the exact variable list
up to permutation, no duplicate variable, zero reported rows and
an empty bindings array. Mark any discrepancy separately.
A row refusal reporting the exact expected length contributes a
count-only check. It remains a failed delivery. No attempt on
this panel changes a historical worker score.

The [reviewer](diagonal_score.py) reconciles completed traces and
the budget ledger. Preserve any route whose fallback later fails
as unreported when no trace exists. A missing trace supplies no
operation counts. Maximal sampled RSS and physical footprint are
lower bounds on process peaks. The supervisor records missing
samples. These readings include the executable and file mappings.
They cannot isolate newly allocated batch bytes. Count-only,
unavailable and incomplete results remain separate from verified
typed empty bags.

## Replay

Build the monitor-enabled ID worker from the pinned source
with Rust 1.100.0. Preserve the revision and executable checksums
in the [private worker directory](../../bench/vldb/wdbench/factor_verified.md).

```sh
cargo +1.100.0 build --locked --release \
    --manifest-path bench/vldb/wdbench/Cargo.toml \
    --features runtime-probe --bin wdbench-ids
```

Return to this artifact revision. Set `STOP` in UTC using
`YYYY-MM-DDTHH:MM:SS`.
Use the pinned query checkout and read-only graph. Choose new
private output directories for every capture. The public summary
contains counts, distributions and digests. Keep original text,
per-query replies and traces private.

```sh
P=bench/results/wd-diagonal
python3 -B -m unittest docs.vldb.test_diagonal_selection
python3 -B -m docs.vldb.diagonal_selection register "$CHECKOUT" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
nice -n 10 python3 -B -m docs.vldb.diagonal_selection capture \
    "$CHECKOUT" "$OUT/schedule.json" --private "$OUT/private" \
    --store "$STORE" --worker "$WORKER" --stop "$STOP"
python3 -B -m docs.vldb.diagonal_score "$CHECKOUT" "$OUT/private" "$OUT/report.json"
```

## Generated disk controls

Before opening the research graph, exercise the same four modes
on the [22-triple fixture](diagonal_fixture.py). Use sixteen
SELECTs with explicit typed answer bags. Include a two-cycle
with no loop, disjoint outgoing and incoming companions, fixed
opposite endpoints and an empty detached group. In one negative
control the projected supports intersect but no value satisfies
both patterns. The ordinary join still has to reject it. Positive
cases cover a repeated atom, independent duplicate witnesses, a
hidden blank loop, distinct integer spellings, duplicate and
unbound VALUES seeds, an OPTIONAL right side with no solutions,
and a variable predicate. Check all binding positions, including
unbound variables, and retain duplicate rows.

Use the [four-order fixture loader](../../bench/vldb/wdbench/factor_panel.py), a fresh
output directory and the same registered worker and limits.
Run the 64 attempts twice and compare the transcript digests
after excluding process samples. The transcript still includes
route outcomes, logical work and peak query reservation.
The generated controls do not use any benchmark query text.

```sh
python3 -B -m docs.vldb.diagonal_fixture "$LOADER" "$WORKER" "$OUT/first" "$OUT/first.json"
python3 -B -m docs.vldb.diagonal_fixture "$LOADER" "$WORKER" "$OUT/second" "$OUT/second.json"
```
