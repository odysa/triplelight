# Independent numeric checks for OPTIONAL branch products

The [earlier subject pass](../wildcard/marginals.md) records how
many mandatory choices lie in each combination of present
children. It also gives the global continuation counts. A second
interpreter reads the HDT directly to recover the continuation
multiplicity at each **bound** child. This experiment concerns exact
bag lengths. It cannot establish projected bindings or their RDF
types.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    G[HDT subject pass] --> A[Presence masses]
    G --> T[Continuation totals]
    A --> I[Length interval]
    T --> I
  end
  subgraph After
    D[Independent HDT posting scans] --> R[Group mandatory edges by subject]
    R --> Y[Read child lists]
    Y --> Q[Visit continuations for shared IDs]
    Q --> B[Direct integer and coefficients]
    B --> V[Check every earlier mass and total]
    V --> C[Compare with optional native attempts]
  end
```

## Registration

The [frozen roster](../../../bench/results/wd-chain-product/reference-plan.json)
uses a single mandatory subject edge and separate singleton
OPTIONALs with outgoing first and second edges. This leaves 37 of
the 73 assigned OPTIONALs. Keep both multi-branch examples first,
then the four questions with an exact prior size, then the other
31. The two selected targets had length intervals spanning 59–60
and 82–84 bits respectively. This is a targeted follow-up to
those bounds. There are 65 distinct predicates across the selected
roles. The [15 generated graph controls](branch_cases.py) include
multiple first witnesses, a repeated predicate under distinct
variables, missing links and continuations, object-only children,
a shared blank node, different integer spellings, a root with two
mandatory edges and an empty mandatory posting.

[The Java adapter](../../../bench/vldb/crj/reference/branches/HdtBranchSizes.java)
uses ARQ to inspect the original `SELECT *` grammar. It evaluates
numeric HDT triples directly. No native engine or prior answer
appears on its input. Authenticate the raw HDT, reverse index and
dependency hashes before opening the graph. Apply and verify the
entire 55-term mapping in the same read-only view used by the prior
HDT controls. The mapping preserves object IDs. Whether mapped
terms were present among the projected cells is outside this check.
A child object ID larger than the dictionary shared range cannot
reappear as a subject. Even if its numeric value equals a subject
number, its outgoing degree is zero.

Collect the primary posting, bounded at 2,097,152 entries, and
group equal subjects without removing multiplicities. Retain at
most 2,097,152 child IDs for the active link. For a present
first edge, scan its child continuations and replace an empty
continuation by one choice. For an absent first edge, scan the
global continuation once per distinct predicate and clip its size
below at one. Compute a direct product for each root with Java
`BigInteger`. Record separately both coefficient vectors and
every global tail total. A second computation in Python must
recover the same integer from the coefficients. Every complete
answer must agree with the earlier subject count vector and
bounds. An inconsistency closes the gate. A refusal supplies no
size. All four prior sizes must be reproduced for any new size
to be admitted.

Each case is limited to 20 million searches, 150 million visits
and either 25 seconds for the first six or 11 seconds thereafter.
Stop starting cases as the shared 510-second panel closes. Retain
refusals and unstarted cases. The fresh JVM has one active processor
and a 1,280 MiB heap. The clock excludes graph authentication and
startup. The enclosing process deadline includes execution and
graph opening. Per-predicate work aggregates assigned questions,
requests and visits. Missing dictionary terms can short-circuit
requests before HDT search. The counters exclude file validation,
index loading and dictionary checks.

The [joint review](branch_compare.py) keeps all 146 native assignments.
At most 74 have an independent posting-scan counterpart. Report
agreement with a complete integer separately from agreement with
both vectors. Preserve the earlier native classifications and
report each incomplete case even if another policy succeeded.

## Reproduction

Use a licensed checkout and local graph following the
[WDBench preparation](../../../bench/vldb/wdbench/README.md).
`MARGINALS` is the earlier subject-pass directory including
`scan.out` and `capture.json`. Use a new directory for each
graph-opening operation. Inputs and raw logs remain private.
The stop time is an absolute UTC cutoff.

```sh
P=docs.vldb.branch_product
R=bench/results/wd-chain-product
python3 -B -m "$P.branch_cases" expected "$OUT/fixture.json"
cmp "$R/reference-fixture.json" "$OUT/fixture.json"
python3 -B -m "$P.branch_cases" reference "$OUT/tiny.json" --tool "$TOOL" --private "$OUT/tiny"
python3 -B -m "$P.branch_scan" syntax "$CHECKOUT" "$MARGINALS" "$OUT/plan.json" --tool "$TOOL" --private "$OUT/syntax"
cmp "$R/reference-plan.json" "$OUT/plan.json"
python3 -B -m "$P.branch_scan" acquire "$CHECKOUT" "$MARGINALS" "$OUT/report.json" \
  --tool "$TOOL" --private "$OUT/stages" --store "$HDT" --index "$INDEX" --stop "$STOP"
python3 -B -m "$P.branch_scan" review "$CHECKOUT" "$MARGINALS" "$OUT/replay.json" --private "$OUT/stages"
cmp "$OUT/report.json" "$OUT/replay.json"
python3 -B -m "$P.branch_compare" "$CHECKOUT" "$MARGINALS" "$NATIVE" "$SCHEDULE" "$OUT/stages" "$OUT/joint.json"
```
