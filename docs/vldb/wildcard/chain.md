# Two ways to count a dependent pair of OPTIONALs

The [projection study](README.md) bounds the number of original SELECT
rows using the mass of roots with no first edge. This experiment computes
the exact scalar for the two-edge case. It changes the projection to
`(COUNT(*) AS ?n)` and leaves the body intact. A correct scalar cannot
certify the original bindings, their order or the cost of delivering them.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Positive root weights] --> B[Private OPTIONAL factors]
    C[Root with a dependent pair] --> D[Ordinary group evaluation]
  end
  subgraph After
    C --> E[Prove a flat two-edge chain]
    E --> F[One pass over weighted live roots]
    F --> G[No first edge · apply global tail size]
    F --> H[First edges · each contributes at least one]
    H --> I[Forward child reads]
    H --> J[Reverse search from repeated endpoints]
    G --> K[Baseline plus one complete correction]
    H --> K
    I --> K
    J --> K
  end
```

The opt-in execution path requires a nonempty mandatory subject star
with a fixed predicate per occurrence and fixed or fresh private
objects. Each subsequent right operand is a singleton basic graph
pattern with no condition. One pair of groups has the form

```sparql
OPTIONAL { ?x :p ?y }
OPTIONAL { ?y :q ?z }
```

The second group can also point from `?z` to `?y`. Both introduced
variables are fresh at their respective steps. Other right operands
can appear before, between or after these two. They are independent
outgoing root leaves with distinct fresh variables or fully determined
by mandatory bindings and constants. The latter preserve each input
exactly once. Reject nested groups, multiple dependent pairs, extra
uses of a nullable variable, filters, variable predicates and other
shapes outside the proof. Restrict this experiment to at most 18
triples. Sixteen root descriptors and two fixed chain records cover
the observed maximum of 17 triples. This capacity was selected after
inspecting the query text.

## Exact contribution

Take one active RDF graph with duplicate-free triples. Let `B(x)`
be the number of mandatory mappings at root `x` times the product of
the private OPTIONAL degrees padded to at least one. A live root has
positive weight. Equal predicates in separate positions retain every
choice of witness for each fresh variable. A fixed predicate and two
fixed endpoints have at most one match. Joins use RDF term identity,
including the lexical forms of typed literals. These rules follow
from [basic graph pattern evaluation](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns),
[LeftJoin](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin)
and [COUNT](https://www.w3.org/TR/sparql11-query/#defn_aggCount).

Write `d(x)` for the number of first edges and `e(y)` for the number
of second edges incident on `y` in the specified direction. Let
`T = ∑ᵧ e(y)` over the whole graph. The bag size is

```text
  ∑ over d(x) = 0 of B(x) max(1,T)
+ ∑ over d(x) > 0 of B(x) d(x)
+ ∑ over e(y) > 1 of (e(y) − 1) ∑ over x with p(x,y) of B(x).
```

When `d(x) = 0`, the first left join leaves `?y` unbound. Every
matching second triple can then extend the mapping, even when its
endpoint has no owner among the live roots. When `d(x) > 0`, each
child contributes `max(1,e(y))`. Charge one per first edge and sum
the remaining nonnegative terms in either order. Repeated heavy
endpoints shared by several roots retain every incident live edge.
For nonnegative addition and multiplication, clamping to one above
the output maximum preserves whether the final result fits in
`u64` and preserves every fitting answer. In particular a subsequent
zero factor can still annul a large intermediate. An oversized result
must report overflow.

## A bound on scalar probes

All three controls share a baseline price `h`. Count one unit per
ordered successor or range count at the snapshot interface. This
includes terminal seeks and unsuccessful required tests. Let
`A = ∑ d(x)` over live roots. If `T ≤ 1` or `A = 0`, no correction
is needed and all three pay only `h`. Otherwise use these prices.

* `TL_OPTIONAL_MASS=chain` uses the known degree of each root, seeks
  each child and reads its second degree. The extra price is `F = 2A`.
* `chain-reverse` seeks each distinct endpoint of the second edge
  and reads its degree. For each degree above one it seeks incoming
  first edges and checks the required and private factors of each
  candidate root. Let `R` be this complete extra price, including every
  failed candidate and terminal seek. Stop when the second degrees
  sum to `T` and all predecessors of the last heavy endpoint have
  been processed.
* `chain-race` pauses the reverse traversal between individual probes.
  Before reading the children at each root, grant the reverse side
  another `2d(x)` probes. Completion is checked immediately after each
  paid probe, including terminal bookkeeping. If it finishes, keep its
  complete correction, discard all earlier forward corrections and
  finish the baseline alone. Otherwise read this root's children.

For `0 < R ≤ F`, let `A₀` count first edges already processed forward
when reverse finishes. The previous allowance `2A₀` was strictly
less than `R`, so the price is at most `h + 2R − 1`. For `R > F`
the price is exactly `h + 2F`. Thus the race uses at most
`2 min(h + F,h + R) − h` probes on a completed scalar comparison.
The late fixture has `F = 6` and `R = 5`, with a correction price
of nine for the indicated root order. A large population of irrelevant
second endpoints can force both full forward work and a wasted equal
allowance in reverse. The [replay checks](charge.py) compare actual
counts on matched executions. The bound concerns scalar calls on an
immutable snapshot. A call can visit many compressed frames, cause
cache activity or hit a resident prefix. It gives no bound on decoded
bytes, elapsed time, process memory or partially executed comparisons.

## Fixed assignments and controls

The [registration](../../../bench/results/wd-chain/registration.json)
fixes the roster and order before examining the independent projected
counts. Among all 2,658 WDBench assignments, 498 are OPTIONAL queries.
Of the 73 admitted by the prior syntax check, exactly 67 have a single
two-edge chain. All 67 are assigned. Fifty-one have only fixed mandatory
objects, one has a reversed continuation and four use the same predicate
in both positions. The shape cells record mandatory binary count,
mandatory width, private width, inverse flag, shared-predicate flag and
frequency. The six excluded shapes remain in the projection study.
No native success, elapsed time or answer size selects the roster.

1. Run 201 primary assignments in three rotations of the forced policies
   above. The scheduler groups ranks by residue modulo three and rotates
   the order of policies for each group.
2. If no assignment was left unstarted for time or disk pressure,
   run the 67 ordinary controls with the OPTIONAL switch absent.
3. With the same gate, run 67 separate race controls requesting a
   packed root source. This uses the registered streaming, fence,
   window, role-based scratch and split borrowing settings. A request
   may be ineligible or declined. Keep requests, declines, emitted
   keys and observed storage events separate from scalar calls.

Preserve failures, timeouts, missing traces, invalid responses and
unstarted assignments. Keep all three denominators. A worker must
emit exactly one canonical nonnegative `xsd:integer` value for `?n`
and finish cleanly for a successful scalar. Check it against the
prior independent sizes, collapsed projection intervals and separately
identified subsequent independent lengths when available. Report
noncollapsed intervals only as consistency checks. Agreement among
the native controls alone cannot verify a result. Keep the original
SELECT ledger unchanged.

Use a fresh one-thread process for each attempt with the shared OS
file cache. Clear inherited `TL_*` and `TRIPLELIGHT_*` settings. Enable
plan tracing for every mode and a separate reservation ledger per
worker. Limits are 1 GiB per query, 64 MiB cache, 64 MiB scratch,
100,000 result rows, 32 MiB response, three seconds per query, two
seconds grace and 60 seconds startup. Require at least 15 GiB plus
scratch free before starting an attempt and leave 90 seconds before
the hard stop. The supervisor samples the child process before and
after the query and at roughly ten millisecond intervals during it.
Report available RSS and footprint maxima as sampled process values.
They include the worker and cache, can miss peaks and have a different
scope from charged query bytes. No elapsed comparison is planned.

## Reproduction

Use the pinned query checkout and read-only local store from the
[WDBench harness](../../../bench/vldb/wdbench/README.md). Set
`CHECKOUT` to the parent of `Queries`, `OUT` to an empty private
directory and `WORKER` to a release directory containing the
`runtime-probe` build of `wdbench-ids`, its revision file and
checksums. Set `LOADER` to the four-order loader release pinned by
`factor_panel.LOADER`. Freeze `SHA` after the Rust gates and before
the native graph trial. Supply `STOP` as a UTC timestamp in
`YYYY-MM-DDTHH:MM:SS` form.

```sh
P=bench/results/wd-chain
python3 -B -m unittest docs.vldb.wildcard.test_experiment
python3 -B -m docs.vldb.wildcard.chain_fixture "$OUT/fixture.json"
cmp "$OUT/fixture.json" "$P/fixture.json"
python3 -B -m docs.vldb.wildcard.experiment register "$CHECKOUT" "$OUT/registration.json"
cmp "$OUT/registration.json" "$P/registration.json"
python3 -B -m docs.vldb.wildcard.experiment lock "$CHECKOUT" "$P/registration.json" \
  --revision "$SHA" --schedule "$OUT/schedule.json"
python3 -B -m docs.vldb.wildcard.chain_fixture "$OUT/control.json" \
  --worker "$WORKER" --loader "$LOADER" --revision "$SHA" --private "$OUT/generated"
python3 -B -m docs.vldb.wildcard.experiment acquire "$CHECKOUT" "$P/registration.json" \
  --revision "$SHA" --schedule "$OUT/schedule.json" --worker "$WORKER" \
  --store "$STORE" --private "$OUT/private" --stop "$STOP"
```

The [generated controls](../../../bench/results/wd-chain/fixture.json)
enumerate original SELECT bags independently on 1,156 distinct triples.
Run all 18 requests under five modes, including the absent global
owner, shared heavy endpoints, a late finish, equal costs, empty
inputs, blank nodes and two lexical forms of the same numeric value.
Repeat on a fresh build of the small store. Publish only aggregate
measurements, generated controls and hashes of private transcripts.

## Checking receipts

```sh
python3 -B -m unittest docs.vldb.wildcard.test_chain_report
python3 -B -m docs.vldb.wildcard.chain_report "$CHECKOUT" "$OUT/private" \
  "$OUT/schedule.json" "$OUT/report.json" --hdt "$HDT_CAPTURE"
```

Here `HDT_CAPTURE` is the private, verified output of the separate
[projection protocol](README.md). Omit the argument to check only
the prior independent evidence. The reducer also accepts an optional
dictionary of subsequent independent lengths through its Python
`report(..., extra=...)` interface and records a separate digest.
The earlier and later checks must remain distinguishable.

```mermaid
flowchart LR
  subgraph Before
    A[Worker response] --> B[Scalar or failure]
  end
  subgraph After
    A --> C[Typed result and independent size]
    D[Terminal operator trace] --> E[Match the three scalar inputs]
    E --> F[Check actual probes against the bound]
    G[Subject projection] --> H[Check missing roots and live edges]
    D --> H
    G --> C
  end
```

Each projected absence contributes at least one mapping. So does each
live first edge. With no private or mandatory binary leaves, the two
unweighted executor counts must equal the corresponding projected
masses. Otherwise their positive supports must agree and the projected
masses must dominate the counts. Multiplying the baseline by the
reported global tail size padded to one must reproduce the independent
upper bound. These extra checks can detect an incorrect decomposition
even when errors cancel in a final scalar.

The report retains every assigned outcome and every complete worker
ledger. `active_exact` requires a successful plan trace in addition to
an independently verified scalar. Probe comparisons require completed
traces from all three scalar strategies and keep overflow separate.
The paired budget and process comparisons require the same valid scalar
on both sides and include native agreement without independent proof.
Their agreement tables report those two classes separately. Process
fields report the maximum and lower median across workers of their
individual sampled maxima, initial readings or increases over initial
readings. Storage events count the fields understood by the pinned
`packed_dispatch.events` parser. These counters cover only the traced
portions of the reader and exclude scalar work inside callbacks.

## Separate packed pool audit

The [storage replay](chain_pools.py) reads the same final packed
stage and makes no extra graph requests. The primary physical event
parser recognizes only a subset of the newer variable scratch sizes.
Use this additional check to keep the filter workspace, any
resident-target source grant and the executor's root descriptors in
their respective accounting domains.

```mermaid
flowchart LR
  subgraph Before
    A[Packed reader events] --> B[Frame and kernel counters]
    C[Worker ledger] --> D[Query reservations]
  end
  subgraph After
    A --> E[Source bytes plus target workspace]
    E --> F[Whole or split grant]
    E --> G[Partial charges and rollback]
    A --> H[Separate source for a resident target]
    C --> D
  end
```

A filter request must equal the sum of its source and target roles.
The trace gives gross pool capacities and directory bytes. Subtract
each directory and check that at least one assignment of distinct
pools could support the reported owner debit and aggregate loans.
Each nonzero portion requires at least one byte. In this serial
single-worker trial a successful split needs at least two portions.
Its gross debit must equal the request and rollback must be zero.
A failed split may have no portions or have acquired some bytes. Its
rollback must equal the entire partial charge. The trace gives no
basis for assigning exact identities to the lending pools.

This check conditions on a completed chain trace with a request.
Keep early refusals, missing activations and unfinished workers
separate. A caller that never asks for a compressed intersection
incurs no charge in this comparison. A filter decline can still lead
to an alternative root source. The distribution of admitted grants
is per request. It excludes posting reservations and separately
reported source grants. Adding these distributions to a query peak
would require an independent proof of simultaneous lifetimes.

```sh
python3 -B -m unittest docs.vldb.wildcard.test_chain_pools
python3 -B -m docs.vldb.wildcard.chain_pools "$CHECKOUT" "$OUT/private" \
  "$OUT/schedule.json" "$OUT/pools.json"
```

## Pinned execution source

The [worker schedule](../../../bench/results/wd-chain/schedule.json)
uses commit `95abebae96eaef164df374dae41237e50dbc41fe`.
The schedule joins that revision to the earlier frozen order and
query hashes. Rebuilding the two files from the pinned checkout
with two distinct Python hash seeds must produce identical bytes.
A dispatch marker confirms that the worker actually contains the
selected OPTIONAL code before starting the native screen.

The [generated comparison](chain-order.md#generated-measurements) reports
both fresh process series, the pre-run probe predictions and the
adverse cases that explain the aggregate.
