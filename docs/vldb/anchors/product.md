# Terminal products of anchored stars

Consider a plain projected bag or a terminal global `COUNT(*)`.
Each component has a root variable, a private sequence witness,
a fixed path endpoint and zero or more ordinary edges incident on
the root. An ordinary edge ends at a constant or a private leaf
variable. Components share no variables. Predicate names and RDF
values may coincide. The proposal keeps the hidden path witnesses
until the component multiplicities have been counted. Its only
materialized binding table is the final flat ID projection.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    B[Join ordinary patterns] --> C[Apply each path condition]
    C --> D[Project or count complete bindings]
  end
  subgraph After
    F[Walk backwards from a component anchor] --> G[One root occurrence per hidden witness]
    G --> H[Test fixed guards and count private leaves]
    H --> I[Multiply component sizes]
    I --> J[One typed count]
    I --> K[Size final flat ID projection]
    K --> L[Replay components into disjoint columns]
  end
```

## Why the multiplicities survive

Write `x p z . z q* a` for the required sequence in one component.
The term `a` is fixed. The root `x` is visible and `z` is hidden.
The same argument applies to a positive closure and inverses.
Let `R` be its set of possible intermediate terms found by walking
backwards from `a`. In the [SPARQL algebra](https://www.w3.org/TR/sparql11-query/#evalPP)
a closure contributes one occurrence per reachable pair, regardless
of the number of internal paths. The star includes `a` through zero
steps. A plus includes `a` only via a positive cycle. An absent
endpoint without a prefix incidence cannot satisfy the whole sequence.

Each distinct pair `(z,x)` with `z` in `R` and triple `x p z`
contributes a separate witness. Projecting away `z` leaves duplicate
root occurrences when several intermediate terms work. For one such
witness check every fixed guard by RDF term identity. A failed guard
sets the mass to zero. Otherwise let `d_j(x)` be the degree on private
leaf `j`. The mass is the product of these degrees, with empty product
one. Even if two leaf predicates coincide, the two variables are free
to bind equal or different values. Distinct RDF triples occur once
in the active graph. Hence repeated identical fixed guards also
contribute at most one. The component size `n_i` is the sum over
its witnesses. The final size `N` is the product of the `n_i`.
An overflow flag must remain provisional until every possible zero
factor at that multiplication has been resolved.

## Direct placement

Choose deterministic orders for components, witnesses and leaves.
The consumer must have no observable ordering condition or slice.
For component `i` the suffix stride `s` is the product of all later
component sizes. Its root value and private leaves repeat with
period `n_i s`. A witness of mass `w` starting at component rank `a`
owns the half-open interval `[as, (a+w)s)` in each period.

For a leaf of degree `d` within this witness, let `t` be the
product of the degrees of the later leaves. Inside the witness
interval the value with zero-based posting rank `j` fills
`[jts,(j+1)ts)` relative to each successive block of `dts`
positions. The root fills the whole witness interval. Witness
intervals partition the component period, and the periods partition
the answer. Each projected variable belongs to one component.
Thus every final ID cell receives exactly one binding assignment.
No leaf is reread for choices of a different component.

A nonempty product requires the final consumer to receive `N × W`
IDs for `W` visible columns. Per witness with all guards and leaves
satisfied, the number of leaf IDs read on replay is at most the
number of leaves times its mass. Summing gives at most
`Σ_i leaves_i n_i ≤ N W` such reads. The placement loops do one
binding assignment per cell, apart from any buffer initialization.
This bound excludes both passes over the closures and prefix
incidences, guard probes, degree counts, allocator overhead,
term decoding and serialization. A huge rejected fan-out can make
discovery dominate output work. The claim concerns a dense ID array.
A consumer accepting compressed output has a different lower bound.

The [column oracle](test_scope.py) compares the resulting cells
to explicit nested Cartesian products on 4,672 small configurations,
including unequal witness masses, duplicate binding groups,
empty leaves and bare roots.

## Frozen native screen

The [scope](scope.py) covers all 1,199 path-family SELECTs. Match
two through four disjoint roots, one fixed-endpoint sequence per
root and at most 16 triple patterns including prefix edges.
All predicate terms must be fixed. Each ordinary variable leaf
occurs once. Exclude coupled roots and shared leaves. The
[registration](../../../bench/results/wd-anchors/scope.json)
specifies the first applicable rejection reason and membership.
Eight qualify, each with two components. All eight had memory
refusals in both archived meeting configurations. Seven have a
bare component and seven exceed 100,000 rows. The remaining small
result has 1,134 rows, a total of six private leaves and no bare
component. This is an opportunity selected after examining historical
results and the independent numerical traversal. The new native
measurements are prospective diagnostics on this set.

Use two isolated settings. The ordinary arm clears experimental
environment variables. The candidate sets only
`TL_FACTOR_ANCHORS=product` in addition to common tracing,
budget reporting and a single Rayon worker. First run all eight
SELECTs, then their eight derived global counts. In source order
alternate which setting runs first and reverse the choice for
the count. Add the [16 typed controls and two other short targets](bindings.md)
as separate SELECT-only negative controls, each with both settings.
Restart the alternation for each of those two groups. This yields
68 attempts. Freeze the worker revision before graph access.

Use a fresh process per query, a 128 MiB query budget, a 64 MiB
cache, a 64 MiB scratch guard and a 12-second query timeout.
The ID worker retains the 100,000-row delivery limit and 64 MiB
serialization limit. A fresh process shares the operating-system
file cache. Record status, activation, any declined work, typed
confirmation when available, charged query capacity, spill,
sampled process RSS and footprint. Separate the derived scalar
comparisons from complete typed SELECTs and comparisons of row
counts only. Retain unstarted requests when the 90-second cutoff
margin or the free-space floor of 15 GiB plus 64 MiB takes effect.
The host is shared and this experiment makes no time comparison.

```sh
python3 -B -m unittest docs.vldb.anchors.test_scope
python3 -B -m docs.vldb.anchors.scope "$CHECKOUT" "$OUT/scope.json"
cmp "$OUT/scope.json" bench/results/wd-anchors/scope.json
```
