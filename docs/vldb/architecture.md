# From a shared adjacency to a weighted path count

## Running example

```sparql
SELECT (COUNT(*) AS ?count) WHERE {
  ?s <urn:a> <urn:A> .
  ?s <urn:b> <urn:B> .
  ?s <urn:c> <urn:C> .
  ?t <urn:d> <urn:D> .
  ?s <urn:left> ?l .
  ?t <urn:right> ?r .
  ?s <urn:edge>+ ?t .
}
```

Three fixed-object restrictions select sources. One selects targets.
The private variables `?l` and `?r` can contribute several witnesses
at a key. The path contributes one Boolean membership result even
when there are many walks. Given the two groups of independent
patterns, let $m_S(s)$ and $m_T(t)$ denote the number of compatible
bindings on each side. The count equals

$$
\sum_{s\in S}\sum_{t\in T}
m_S(s)m_T(t)\,[s\;\mathrm{edge}^{+}\;t].
$$

This follows by partitioning the natural join by its two bound endpoints.
Within a partition the private bindings are independent, so the number
of pairs of bindings is the product of the two masses. Sharing a variable
other than the path endpoints can invalidate this argument. `COUNT(DISTINCT …)`,
unbound keys, correlated expressions, zero-length paths and nested
optionals need their own semantic checks. The synthetic
[mirrored study](attribution.md#the-integrated-held-out-comparison)
includes a weighted SELECT as a separate control. A SELECT without
`DISTINCT` pays for every emitted duplicate.
An aggregate alone cannot reveal a loss of multiplicity compensated by a
spurious result elsewhere.

### The same query through a compressed relation

The [first fixture](example/check.py) contains 25 triples.
Its factors contribute twelve candidate bindings and eleven
positive results. Now make a copy of each of `s1`, `h` and `t2`.
For every original edge, include every combination of copies at
both ends. Preserve the IDs of the private witnesses. The
[expanded fixture](example/aliases.py) has 39 triples. Two
membership maps and 24 representative triples recover the
entire relation. Map a selected source through the subject
partition and a selected target through the object partition,
adding witness multiplicities within each class.

| Same 39-triple graph | Endpoint demands | Minimum events | Paired events | Count |
|---|---:|---:|---:|---:|
| Full term lists | 9 | 17 | 30 | 23 |
| Grouped, charge empty continuations | 4 | 8 | 14 | 23 |
| Grouped, skip known empty continuations | 4 | 7 | 12 | 23 |

The independent comparison enumerates all 25 candidate bindings.
Of four class demands, three contribute to the count. Multiple
interior witnesses still prove only one Boolean path result.
The physical trial accepts supplied factor entries and tests
the first and last rows. The middle row prices a separate
logical intervention. Each paired comparison uses the same
literal meeting rule on its own event sequence.

## Implemented boundaries and intended composition

The left side shows a possible row plan. The optimizer can already
choose specialized routes, so actual control plans must be observed.
The right side shows native execution at `e2057861`. The
[recorded counts](example/README.md) use this path on ordinary
and shared permutations. Dashed arrows show where evidence
for broader plan selection or row replay is still needed.

```mermaid
flowchart LR
    subgraph Before[Row plan when selected]
        X[Independent orders] --> Y[Scan and join]
        Y --> P[Candidate bindings]
        P --> W[Closure membership]
        W --> C[Count or SELECT]
    end
    subgraph After[Native weighted count]
        I[Logical orders] --> L[Private frames and OSP-backed POS]
        L --> S[Ordered access]
        S --> T[Accepted projection or fallback]
        T --> F[Sorted keys with binding counts]
        F --> A[Implicit demand]
        A --> R[Competitive reachability join]
        S --> R
        R --> D[Weighted count]
        F -.-> H[Row replay for SELECT]
        M[Representation and budget estimates] --> T
        M -.-> A
        U[Reservation and cancellation] --> F
        U --> R
    end
```

The first two-axis [product implementation](../crj-products.md) handles
one unary constraint per side. A later [factor producer](../../crates/triplelight-exec/src/agg/count/weighted.rs)
and [path dispatch](../../crates/triplelight-exec/src/path/source/factors.rs)
handle the seven-pattern count above. The recorded cases include
one constraint per side, multiple local constraints, private
witnesses and a coupled negative control. Changing the two
private variables to one shared variable disallows the scalar
product and returns the query to explicit demands. The supplied
weights on grouped storage remain a separate measurement. The
[mask experiment](../crj-posting-fan.md) consumes two legs with a shared
center. Its candidate relation is a union of products indexed by that
center. It cannot be replaced by one global product without adding
spurious pairs.

| Owner | Information crossing the boundary | Invariant and rejection behavior |
|---|---|---|
| Storage | Ordered prefix, seek, count, optional intersection and representation metadata | One snapshot, permutation, dictionary and ID order. Check each donor before exposing bytes. Unsupported fast paths decline before emission. |
| Plan | Choice, estimates, capability checks, applicability reason | Statistics may change work only. Exact execution decides answers. Forced choices and ordinary fallback remain available. |
| Factor producer | Sorted distinct IDs, positive integral masses, retained byte charge | Count private witnesses once. Check sums and products. Return no speculative rows on refusal. |
| CRJ | Two role-specific ordered traversals, demand and certificate policy, live prefix budget | One event per neighbor or list end. Test prior evidence before advancing. A paired round always pays both sides. |
| Runtime | Admission, release, cancellation, spill and peak counters | Attribute private allocations once. Observe process RSS, cgroup peaks and shared caches separately. |
| API | Owned RDF terms, IDs or HTTP results | Shared SPARQL semantics, different clocks. Preserve types, language tags, unbound positions, duplicates and applicable ordering. |

### Term identity, grouping and path evidence

These three boundaries can be tested independently of the running
example. Each has a different condition for applying an optimization.

**Term order.** The [core value encoder](../../crates/triplelight-core/src/value_id.rs)
(#691) accepts one exact spelling per supported value within a tag.
An unencodable term must retain its original spelling in the dictionary.
The integers `"3"^^xsd:integer` and `"03"^^xsd:integer` compare
numerically equal but remain distinct terms. Unsigned ID order applies
within a tag. [Mixed numeric cuts](../numeric-filter-cuts.md) require
the promotion rules. The default disk writer still uses dictionary IDs.
The [source-order writer study](../../bench/vldb/value_study/README.md)
uses the separate implementation in #693, held out of the default
writer. Its measurements apply to those experimental builds.

**Ordered counts.** The opt-in [grouped operator](../optimizer.md#grouped-counts-over-ordered-strings)
(#729) splits a mandatory pattern at one shared variable. For a strict
comparison of bound `xsd:string` operands, each shared key contributes the product
of the left multiplicity and the qualifying right mass to a lower
label's count. Count the key once if it contributes. For distinct
partners, take the union across keys. Adding the per-key cardinalities
would double-count a partner seen under two keys. A proof that the
arms agree up to renaming lets `mirror` reuse one ranking for both
directions when counting distinct partners.

Leave `TL_LT_GROUP` unset for ordinary evaluation. The [admission
checks](../../bench/vldb/sp2/group_counts.md#execution) in #737 return
to that evaluator when a mandatory fixed prefix is empty or an explicit
forced-spill threshold accompanies a scratch directory. The directory
alone permits the optimization. Nonempty prefixes can still join to
nothing. Record the selected strategy separately from any timed pass.

**Common-goal CRJ.** Leave [`TL_CRJ`](../optimizer.md#competitive-reachability-joins)
unset for ordinary path evaluation. The opt-in [weighted schedule](../../bench/vldb/crj/composite/MODEL.md) (#721)
can share one persistent opposite traversal across a fixed demand
order. A selected delivery costs `p`, plus `q` on the first visit to
its posting key. Each opposite delivery costs `p + q`. List ends
count. A completed eligible negative search can publish a closed set
so later roots skip covered lists. An unfinished search cannot publish
that certificate. The [packed variant](../../bench/results/crj-packed-01/README.md)
(#725) changes where pending marks live. Compare it with separate
marks under the same opposite-first tie rule to isolate memory charges.
Changing the tie rule can also change deliveries.

### Where storage and execution can change the bag

The [bound selection experiment](https://github.com/odysa/triplelight/blob/f0200c22a29888e8962f972d724ef52e66ce9f47/bench/vldb/crj/bound_selection.md)
moves a path test to a producer only after its key is bound.
It first derives the original suffix order from unfiltered witnesses.
A failed preview leaves the order unchanged. In four WDBench training
cases, it reduced the sum of join outputs from 50,971,628 to 340,418
at 1 GiB. The inferred path-test count increased 3.00%. The comparison
includes repeated bindings. It neither counts graph edges nor predicts
elapsed time. Across all seven cases the largest reservation was
unchanged.

The [row replay experiment](https://github.com/odysa/triplelight/blob/6970eab1b94a4c56be38da709698a2d6f0930c3f/docs/crj-replay-integration.md)
changes how an explicit demand refers back to each occurrence.
Alternative layouts can store an ordinal, borrow endpoint fields or
link repeated occurrences. Commit must restore bindings in the original
order. On refusal every borrowed field must still be recoverable.
These layouts are distinct from a factor carrying weights and a
separate replay recipe. On a 25,519-triple planted graph, all 126
requests matched the independent bag. The 108 alternatives matched
their hash controls on the ordered trace and counters. The experiment
holds search fixed when both policies fit. A smaller layout may change
admission and therefore which traversal runs.

### What a trace must demonstrate

1. Record the actual plan, fallback reason, graph, snapshot, formats,
   worker revision and all controls. Check whether each requested
   component was used. A switch alone is insufficient.
2. Measure local and donor bytes, decoded frames, seeks, input keys,
   candidate multiplicity and materialized rows. A streamed Cartesian
   loop still performs one test per candidate.
3. Record logical events, delivered edges, list ends, physical reads,
   reuse, scheduling CPU or wall time with its clock explicitly named,
   and the certificate family used by the offline solver.
4. Check the independent typed result before comparing time. If the
   neighbor order changed, recompute the oracle using that order.
   For a transposed sweep exchange both endpoint roles and path
   orientation. For a positive self-pair require a nonempty path.
5. Separate trace runs from measured latency. Keep private query text and graph IDs out of public evidence.
   Public artifacts contain aggregate work, checksums and query IDs.

See [the experiment ledger](experiments.md) for the existing evidence
and [the protocol](roadmap.md) for the missing integrated controls.

## Level 4 experiment on one physical relation

Can one physical edge support both traversal directions and all
six logical orders? Three original prototypes share one ID interface.
The letters below follow the [experiment registration](roadmap.md),
which uses D for the prototype called A in its own document.

* [D](../unified-succinct.md) groups distinct subject–predicate
  pairs, transposes the groups and then expands their unequal lengths.
  Rank and select on a single object sequence support reverse access.
* [E](../unified-adaptive.md) assigns edge slots by predicate and
  tile, supports reverse probes and can selectively duplicate missing
  parts of a neighborhood. Charge the inverse directory in every arm.
* [F](../unified-radical.md) shares predicate–object stars over
  subject intervals. A transpose of rule memberships carries redundant
  information. Changes of role in the [path algorithm](../unified-radical.md#weighted-positive-reachability-over-the-grammar)
  preserve shared term IDs.

The [G experiment](role-classes.md) merges equal subject rows and equal
object columns. Cost each ID map separately. At a change of role, two
classes with the same minimum need not have the same members. The
number of witnesses at their intersection determines a join weight.
For a positive path through those classes, only existence matters.

The diagram compares the current controls with the experiment.
Each logical order may cost a scan, a sort,
a materialized index or a composition of navigation steps.

```mermaid
flowchart TB
    subgraph Current[Before · current controls]
        ID[Dictionary IDs] --> R[Sorted runs]
        R --> A[Independent SPO PSO OSP POS]
        R --> B[Shared frames including OSP-backed POS]
        A --> C[Production reader]
        B --> C
    end
    subgraph Experiment[After · isolated candidate]
        N[Sorted SPO IDs] --> D[Build and serialize]
        D --> E[Edge payload]
        D --> M[Navigation and framing]
        D --> P[Replicas if any]
        E --> O[Reopen without source]
        M --> O
        P --> O
        O --> C1[Complete SPO check]
        C1 --> C2[Executor bridge]
        Q[Dictionary and manifest] --> C2
        O --> V[Six ordered views]
        V --> K[Prefix range seek count]
        V --> I[Intersection with emission or count]
    end
    K -.-> F[Weighted factors]
    C2 -.-> F
    I -.-> F
    V --> T[Forward and reverse role cursors]
    A2[Supplied endpoint weights] --> T
    F -.-> T
    T --> W[Weighted path count]
    T -.-> P2[Restore terms and replay bindings]
```

Solid arrows include the [compressed traversal trial](https://github.com/odysa/triplelight/blob/ebc037623b696a6fa5226edbc792228d115c9e8c/bench/vldb/unified/trial/roles.md)
with supplied factors. Dashed arrows need separate evidence of
end-to-end dispatch.
An [executor bridge](../../bench/vldb/unified/bridge/README.md) opens
one candidate plus the exact dictionary and manifest, with no native
index fallback. Its opening SPO scan verifies the exported row count,
order and digest. This can warm the data and requires separate timing.
It leaves the other five orders to independent tests.

A `visit` callback can stop a scan. The bridge resumes it with up to
three successor intervals per 4,096-row batch. An index that sorts a
whole range before the first row may repeat that sort for every batch.
Charge all work to find a neighbor or the end of its list. Report
private batch buffers and sort allocations outside the query budget.

### Cost of traversing a shared class

For predicate `p` and original ID `x`, a forward cursor scans the
`p`-successors of its subject class in original ID order. A new
neighbor contributes two independent facts. Its object class
certifies a direct target hit. Its subject class can supply another
outgoing list. Reverse traversal exchanges the roles. A root is
already scheduled for expansion but its initial presence cannot
prove a positive cycle. For a star, handle the actual term
diagonal separately, including any duplicate endpoint weights.

With one common term order, [retaining first arrivals](role-masks.md)
in either role preserves whether the two searches have a common
positive witness at corresponding cuts. A larger permitted overlap
certificate can decide sooner. Endpoint exclusions and bounded
meeting labels require additional marks. Neither condition follows
from equal final reachable sets alone.

The [logical prices](role-events.md) count neighbor events and list
ends. [Physical exposure](role-exposure.md) separately charges cursor
buffers and aliases fetched to expose those events. Skipping a
known-empty continuation still pays the initial root end if the
root has no neighbors. [Retirement](role-retirement.md) releases
a row immediately after its final demand. In a reverse-only plan
process a column at a time instead. The scalar is insensitive to
this reorder. A row-producing operator must honor its requested
output order and preserve bindings.

The [support reader](role-support.md) removes a direct-hit key
after its last use. A completed reverse search can credit
all remaining positives in one column and close. A partial
search can close too once every unserved source has been
reached. To preserve literal meetings, [minimum witnesses](role-reuse.md)
record one positive ID and its opposite key for each live
class. The [late variant](role-seed.md) keeps the pending seed in
the cursor header. Returning through another class member is
a positive arrival. The [supplemental tests](role-seed-alias.md)
exercise that condition on incoming and outgoing aliases.
The [vector forecast](role-vector.md) checks capacity and
movement separately, including the old and new tables at lift.

### Reusing positions in the relation worker

In the compressed reader a visited position identifies an endpoint
and its position in the opposite order. The [single-entry cache](../../bench/results/role-first-01/links/README.md)
can remember just the endpoint or install the inverse mapping too.
Both writes compete for slots. Check the identity
`positions = decoded positions + cache hits` before inferring a
benefit from inverse hits alone.

[Gap pages](../../bench/results/role-first-01/pages/README.md) cover 16
positions per direction. The first gap starts at the domain minimum.
Later gaps start one past the preceding endpoint. Hits and refused
writes both advance the cursor. Traversal from the start supplies
this predecessor. An arbitrary seek may lack it. A tag mismatch or
unrepresentable gap requires decoding. Wider fields leave room for
fewer pages. The 128 KiB table budget excludes the separate learner,
cursor state and other allocations. These policies belong to the
weighted relation worker.

### Logical operations and cost attribution

The [Rust relation interface](https://github.com/odysa/triplelight/blob/5a11acbd898072132d5ee0f8239a651b5ff9ea0f/bench/vldb/unified/contract.rs)
consumes sorted SPO triples of opaque 64-bit IDs,
including zero and the maximum ID. Duplicates leave a single edge.
Check results again after opening the serialized image alone with
the same format version. Every visit emits canonical `[s,p,o]` rows
in strictly increasing requested order, accepting SPO, SOP, PSO, POS,
OSP and OPS. Prefix values follow that order. The first unbound
coordinate lies in the half-open interval `[lo,hi)`. A missing upper
bound includes the maximum ID. A rejecting sink stops delivery
immediately. Charge work already performed before the first delivery.

| Request | Contract mapping | What needs separate evidence |
|---|---|---|
| Membership | Fully bound visit with `(0,None)`, stop after one | Work on absent edges and duplicate input |
| Pattern scan | Put bound positions first, visit remaining positions in order | Enforce repeated-variable equalities and any extra filters, charge reordering |
| Ordered range scan | Visit with prefix length zero to two and explicit bounds | Empty range, out-of-domain positions, stop after the first or the last row |
| Prefix count | `count` on any prefix | Default enumerates, a native cardinality path needs activation counts |
| Seek | `seek` at lower bound | Default stops at first visit, a fresh seek need not preserve cursor state |
| Forward and reverse | PSO with `[p,s]` and POS with `[p,o]` | Charge both directions and inversions separately |
| Predicates for an edge | SOP with `[s,o]` | Fixed-predicate lookup cannot substitute for a wildcard |
| Intersection and count | `intersect` and `intersect_count` on two length-two prefixes, compare final IDs | Default buffers the left list and scans the right, count uses the same stream. IDs must use a common domain. |
| Multiway join and aggregation | Compose ordered access and higher operators | No general join, grouping, typed evaluation or HTTP boundary in this trait. Report absent adapters as unsupported. |

### Implemented controls

The [reference implementations](https://github.com/odysa/triplelight/blob/5a11acbd898072132d5ee0f8239a651b5ff9ea0f/docs/vldb/unified.md)
encode SPO alone, cyclic SPO/POS/OSP, or all six orders with one
codec. A full key and offset every 128 rows support page search.
Each delta stores the first changed field, its increment and the
remaining absolute IDs. A direct seek pays a binary search and
decodes at most one page before delivery. To synthesize another
order, inspect the best available prefix and sort matching rows.
Even a one-row request can require buffering a whole list.

These three controls pass the common Rust checks on all 256 subsets
of a two-ID cube and six additional boundary fixtures, with duplicated
input, fresh open and reopen. A 4,096-row reverse seek exposes the
buffering cost. The triangle test joins three fixed predicates at
one subject, keeping each pair of witnesses and comparing the count
with enumeration. This establishes a reference for candidate tests.
The deployed four-order reader and end-to-end SPARQL trial each
require separate controls.

### Physical accounting

1. Reconcile the entire image with four disjoint charges for payload,
   navigation, replicas and framing including padding. Count the term
   dictionary once per full store. Add any external files and all
   ID maps. Identify what independently recovers an edge in each
   direction. A second list stored as a navigation vector can carry
   redundant information even if there is one field called payload.
   Report auxiliary information that survives a fresh open separately
   from any reconstructed resident copy. The [directory analysis](navigation.md)
   gives a controlled family for checking such claims. Holding its
   rate to the minimum can force [extra payload bits](directory-joint.md)
   even with adaptive probes. The [finite code](directory-modal.md)
   prices single-answer reverse lists with no forward operation.
   An index with six ordered views must also charge for the other
   access paths.
2. Distinguish the cost of building from sorted IDs from ingestion.
   Charge parsing, dictionary construction, remapping, deduplication,
   external sorts, merge passes, image writing, reopen and any rebuild
   separately. Track CPU, elapsed time, run volume, bytes written and
   reread, allocation high-water marks, resident memory and temporary
   disk including simultaneous old and new files.
3. `METERED=false` means the work vector lacks a complete accounting
   rule. Otherwise `read_bytes` counts nominal index bytes inspected
   with repetition, `decoded` counts reconstructed full triples including
   emissions, `sorted` counts positions or rows submitted to a runtime
   sort and `buffered` counts transient appends. None directly counts
   partial ID decodes, resident bytes, physical I/O or hardware misses.
   Instrument these separately. Divide bytes by returned edges for
   nonempty lists. Report absolute bytes and seeks for empty lists.
4. For each order and prefix length, give bounds and measured work
   for finding the first row, the next row, the last row, a miss and
   a full scan. Name costs in terms of input edges, returned edges,
   degrees, visited blocks and temporary results as applicable. Report
   compressed and decoded execution separately. A correct answer from
   an unobserved fallback cannot establish direct compressed execution.

Connect the measured access paths to the same query above. Charge
both the restricted source intersections and the target lookup.
Measure private witness counts, factor size, candidate pairs and
weighted outputs. Freeze the order seen by the event oracle or
recompute it for the changed traversal. A single logical event can
induce many navigation steps, and the same physical block can supply
many events. The [registration](roadmap.md) separates these effects.
