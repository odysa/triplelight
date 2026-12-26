# Which WDBench queries could an execution change recover?

The [audit](gap_audit.py) checks the [ten full schedules](../../../docs/vldb/wd-funnel/README.md)
and the separate [V5 diagnostic](../../results/vldb-packed-v5/README.md).
The [initial replay](../../results/wd-output-limits/coverage.json) and
[additional exclusions](../../results/wd-output-limits/coverage-bounds.json) contain only
case IDs, hashes, counts and classifications. No graph, engine or network access is needed.

```mermaid
flowchart LR
  subgraph Before
    F[Full schedules] --> S[Per-run scores]
    V[V5 controls] --> P[Built-index comparisons]
    D[Mapped HDT lengths] --> C[Delivery ceilings]
  end
  subgraph After
    S --> G[Unmatched IDs by output constraint]
    C --> G
    D --> Z[Zero plus projected header]
    Z --> R[Independent rescore of V5 completions]
    P --> R
    G --> A[Projected reverse-star eligibility]
    Q[Checked query syntax] --> A
    Q --> Z
  end
```

## The remaining cases

Of 2,658 IDs, 1,209 matched in every full schedule and 1,215 in at least one.
These are set counts across builds and interfaces. Each historical score stays unchanged.
The 1,443 IDs with no match in those schedules divide into four disjoint groups.

| Cases | Evidence | Next comparison |
|---:|---|---|
| 1,277 | Independent answer length above 100,000 | A higher output limit requires a separate experiment |
| 29 | Small answers with independently witnessed blank terms | A comparison supporting blank renaming |
| 115 | No independent exact size or over-cap proof | Obtain independent sizes first. Snapshot evidence alone excludes 40 |
| 22 | Other lengths within 100,000 | Examine the outcome and reference for each ID |

The [bound replay](gap_bounds.py) starts with 1,269 independent exclusions and 30 more
based on native probes. It indexes the later independently measured SELECT lengths above
the cap. For each unresolved target, the [embedding verifier](../../../docs/vldb/injection/README.md)
checks whether one measured source has a distinct target witness for every source witness.
A single such branch suffices for a lower bound. All source variables have to be recoverable.
Projection preserves bag multiplicity. The replay never uses a new bound as a source.

Eight more IDs qualify, including one with a previous native exclusion. The V5 physical
panel supplies eleven further bounds on distinct cases. All eleven hit the memory limit
in every full schedule. The 1,317 combined exclusions leave 75 sizes open. The historical
comparison ceilings fall from 1,360 to **1,352** with independent evidence and from
1,330 to **1,312** when including snapshot arithmetic. The latter depends on the
original conversion and stored indexes.

The [cumulative release](../../../docs/vldb/output_limits/wildcard.md) supplies the aggregate ceilings.
The direct and path receipts, prior references and earlier path checks recover all 1,266 exact
sizes within the cap. This includes the separate 1,280 MiB path diagnostic. Earlier failed gates
retain their original outcomes. The audit uses no worker length as an independent reference.

The same status recurred in all ten schedules for each of the 22. Fourteen hit the worker's
blank-node check, one the byte cap and seven the memory limit. Three memory cases already
have ordinary references and [separate recovery trials](../../../docs/vldb/output_limits/archived.md).
The [registered binding check](../../../docs/vldb/anchors/bindings.md) covers the three
unverified positive memory cases exactly, with 21, 276 and 1,134 rows. The registration
supplies no answers. The remaining memory case is empty.

## An independent check across two experiments

An exact zero and the projected names determine the complete empty SELECT bag.
Replaying this rule reproduces all 113 ordinary empty fingerprints and the
[earlier diagonal proof](../../../docs/vldb/diagonal-results.md) for `multiple_bgps/139`.
The mapped HDT subject scan supplies the zero independently of the built indexes.
This extends the available ordinary reference set from 1,219 to 1,220 for this replay.
All ten full attempts on that ID still failed on memory. No positive length suffices
for this construction.

V5 has 184 cases and 38 arms. The independent comparison covers 72 distinct answers
and 2,726 of 6,992 attempts, including 14 HTTP and 14 embedded completions of
`multiple_bgps/139`. Five attempts per interface on that ID hit the memory limit.
The remaining 38 V5 completions use isolated blank normalization for `multiple_bgps/450`.
Their built-index digest and independent size do not establish an ordinary typed match.

## Reverse-star scope

The [structural check](anchor_eligibility.py) follows sequence lowering and the projected
edge guards at `becb4738f`. A fixed predicate connects two distinct variables and its object
feeds a single-link star ending at a fixed target. Either a sequence hides the middle
variable (178 cases) or a second atom leaves it projected (four). Of these 182 cases,
89 matched in all ten schedules and 93 independently exceed the cap, with 91 exact sizes and two
thresholds. The three persistent memory refusals are all over cap. Under these limits
this operator alone can add **zero** matching case IDs to that union.

For resolved links and at least 32 MiB still available, an independently measured
prefix size `m` gives a discovery limit `L = min(m // 16, 262144)`. The initial
walk permits `8L` edges. A standalone reverse star gives its exact reached node
count `n`. A matching positive closure with `k` results bounds `n` between
`max(1,k)` and `k+1` because a cycle may already include the anchor.
More than `L` nodes force a stop. All scanned edges lie inside that node set,
so a single RDF predicate contributes at most `n²` distinct edges. If both
upper bounds fit, discovery finishes. Ten cases must stop and twelve must
finish under these assumptions. The rest lack sufficient bounds. These are
conditional statements about the initial walk. They establish neither actual
dispatch nor successful resumption, latency or memory savings.

## Replay

Run from the repository root with Python 3.10 or newer. The unit tests use public
evidence and small generated queries. Full reproduction additionally needs the
[pinned source checkout](README.md) with its five unmodified query files.

```sh
python3 -B -m unittest bench.vldb.wdbench.test_gap_audit bench.vldb.wdbench.test_gap_bounds
python3 -B -m bench.vldb.wdbench.gap_audit "$CHECKOUT" | cmp - bench/results/wd-output-limits/coverage.json
```

To verify all overlap decisions, supply the two retained aggregate files `scan.out`
and `capture.json` from the [OPTIONAL study](../../../docs/vldb/output_limits/wildcard.md).
The replay rechecks the complete prior ledger, including every original assignment.

```sh
python3 -B -m bench.vldb.wdbench.gap_bounds "$CHECKOUT" "$WILDCARD" | cmp - bench/results/wd-output-limits/coverage-bounds.json
```

## Frozen runner references

The [exporter](gap_reference.py) checks source and graph identities, includes an origin
for every answer and verifies the result through [the runner](run.py). Supply a new
output path. Both files contain all query hashes and no query text or RDF bindings.

```sh
WDBENCH="$CHECKOUT" python3 -B -m unittest bench.vldb.wdbench.test_gap_reference
python3 -B -m bench.vldb.wdbench.gap_reference "$CHECKOUT" "$OUT/ordinary.json"
python3 -B -m bench.vldb.wdbench.gap_reference "$CHECKOUT" "$OUT/isolated.json" --isolated-bnodes
```

Use `--suite full --reference "$OUT/ordinary.json"` for the ordinary comparison.
Only the separate `--isolated-bnodes` protocol can use `--reference "$OUT/isolated.json"`.
It adds one independently normalized single-blank reference, `c2rpqs/526` (1,193,507
rows). The ordinary set includes `c2rpqs/143` (709,993 rows). Each exceeds the standard
row cap. The runner checks store cardinality at startup. Keep the source HDT, mapping
and build receipts to establish the store identity separately. These composite files
are distinct from the historical Jena-only artifact.
