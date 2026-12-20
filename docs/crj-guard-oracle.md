# Comparing bounded emptiness checks across bindings and graph scopes

The [finite comparator](../bench/vldb/crj/guard_oracle/) asks how often
a disconnected product can safely be skipped before generating rows.
Each **frame** is one input binding and one active graph. A guard may
certify that a frame has no extensions. It may also abstain. The ordinary
join then decides the result. The [study](../bench/results/crj-guard-oracle/synthetic.json)
uses synthetic integer IRI graphs and modeled index operations only.
It neither alters the engine nor estimates corpus speed.

```mermaid
flowchart LR
  subgraph Before
    S[Single empty input in the default graph] --> T[Two star sweeps]
  end
  subgraph Comparison
    C[Fixed graphs, seeds and scopes] --> B[Independent nested loops]
    C --> E[Guard traces]
    E --> V[Replay each operation on its active graph]
    B --> V
    V --> R[Projected bag, missed empties and costs]
    C --> D[Optimal proof per reuse class]
    D --> K[Whole-request knapsack]
    K --> R
  end
```

## Design and independent checks

The 962 requests include all 576 ordered support-set combinations for
two and three spokes over three keys. The remaining requests cover
two to five spokes, alternating orientations, fixed and free endpoints,
an independent factor, holes, late matches, empty factors, duplicate
seeds and two cyclic counterexamples. A predicate may be present in
the dictionary with zero matching triples.

A direct nested-loop interpreter constructs each solution bag. A missing
binding or explicit unbound value imposes **no equality**. GRAPH with an
unbound graph variable enumerates named graphs. A merged default graph
uses set union, possible here because the synthetic terms are IRIs.
Every unmatched OPTIONAL input contributes one survivor, even if both
named graphs have no match. The projection hides leaves and preserves
their multiplicities. Cache hits must preserve every duplicate input.

There are 1,974 frames, 1,208 with no extension. For 516 requests all
frames are empty. **72 of these still have a nonempty projected bag**
because of OPTIONAL. Using the default graph for every scope would
falsely suppress live extensions in 168 requests. Treating an unbound
slot as an ID would do so in 120. Dropping unmatched left rows changes
132 bags and replacing projection with set semantics changes 482.
These negative controls can overlap.

## An exact oracle for a restricted class of proofs

A count costs one operation and may prove that a relation restricted
to the seed and constants is empty. Otherwise a proof uses ordered
successors of projected supports \(S_i\) for a single unbound variable.
A legal seek target is at most the greatest lower bound justified so far
for this variable. An exhausted support proves emptiness. We disallow
new intermediate bindings or cross-variable inference in this model.

For each variable begin at \(b_0=0\). Write \(s_i(b)\) for the first
key in \(S_i\) at least \(b\), using infinity for exhaustion. Compute

\[
 b_{r+1}=\max_i s_i(b_r).
\]

This is an **offline** recurrence. The maximizing support is known from
the complete instance. After \(r\) paid probes no legal sequence can
justify a larger bound. Inductively each legal target is at most \(b_r\)
and every successor is monotone. A probe of the maximizing support at
\(b_r\) attains the next bound. Infinity thus gives the shortest
certificate. A finite fixed point belongs to every support. Different
variables cannot advance each other's bounds, so take the shortest
among them and a possible one-call empty count.

The oracle allows reuse within a request only for identical active
graph identities and bindings on all relevant slots. For class \(j\)
let \(c_j\) be that shortest cost and \(m_j\) its number of frames.
A proof saves exactly \(m_j\) frames. Under a budget \(B\), maximize
\(\sum_j m_j x_j\) subject to \(\sum_j c_j x_j\le B\) and
\(x_j\in\{0,1\}\). Ordinary descending-budget knapsack is exact under
this reuse rule. Two empty cyclic frames have overlapping projections
on every column and cannot be certified at any budget. This oracle
does not bound stronger join algorithms or partial reuse across classes.

Breadth-first enumeration checks the local recurrence on all support
families of arity one through four over three keys. Subset enumeration
checks the global allocation on every request. A separate operation
replayer rejects illegal targets, fabricated successors, cross-scope
reuse, omitted frames and budget overrun.

## Coverage and cost

Each column gives the number of empty frames certified. Every budget
applies to one complete request across all input rows and graph scopes.
Profiles are intentionally adversarial and overlap, so they do not
estimate prevalence.

| Model | 4 calls | 8 | 16 | 32 | 64 | 256 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Restricted star1 | 349 | 385 | 385 | 385 | 385 | 385 |
| Pairwise intersections | 493 | 807 | 1,048 | 1,170 | 1,186 | 1,186 |
| Two scoped sweeps | 531 | 851 | 1,045 | 1,181 | 1,181 | 1,181 |
| Refresh stale supports | 531 | 852 | 1,046 | 1,190 | 1,206 | 1,206 |
| Also share equivalent frames | 555 | 956 | 1,156 | 1,190 | 1,206 | 1,206 |
| Also delay free-factor counts | 597 | 916 | 1,068 | 1,102 | 1,190 | 1,206 |
| Offline maximum | 1,104 | 1,170 | 1,190 | 1,206 | 1,206 | 1,206 |

The restricted model applies the opt-in star1 proof only to one
unbound seed on the concrete default graph. All other models consider
seeds per scope and allocate calls round robin. Pairwise checking can
miss an empty common intersection even when every pair intersects.
Refreshing only supports whose last key is below the current lower
bound avoids redundant probes. Sharing keeps this rule and reuses
the final decision for the entire equivalent class.

| Model, budget 32 | All calls | Seeks | p50 calls | p95 | p99 | Missed empty frames |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Restricted star1 | 2,434 | 2,434 | 2 | 6 | 8 | 823 |
| Pairwise | 11,752 | 8,626 | 9 | 32 | 32 | 38 |
| Two scoped sweeps | 8,299 | 5,173 | 7 | 29 | 32 | 27 |
| Refresh stale supports | 7,207 | 4,081 | 4 | 25 | 32 | 18 |
| Also share equivalent frames | 6,447 | 4,134 | 4 | 19 | 32 | 18 |
| Also defer | 7,387 | 5,846 | 4 | 32 | 32 | 106 |

At 32 calls the shared model saves 760 calls over independent
refreshing but makes 53 more seeks. Its remaining misses are 16
alternating-hole frames and two cyclic frames. On the initial 898
requests, delaying independent counts for two free endpoints reduces
6,215 calls to 5,579 with unchanged coverage. Adding 64 requests with
an empty independent factor reverses this result. Deferral loses 88
proofs and increases total work. The equal-price model excludes graph
enumeration, cache lookups, physical I/O, materialization and scheduling
overhead. Real deployment requires separate cost and bag checks.

## Replay or submit a candidate

```sh
m=bench.vldb.crj.guard_oracle
python3 -B -m "$m" --verify bench/results/crj-guard-oracle/synthetic.json
python3 -B -m unittest discover -s bench/vldb/crj/guard_oracle -t .
python3 -B -m "$m" --emit shared --budget 32 > sample.json
python3 -B -m "$m" --compare sample.json
```

Use the emitted schema and generator order for a future candidate.
Each request reports the projected bag digest and one record per frame.
Use `{"steps": [...]}` for fresh work or `{"reuse": j}` for an earlier
equivalent decision. A step is `["count", atom, result]` or
`["seek", atom, column, target, result]` with zero-based coordinates
and `null` for exhaustion. The first zero count or exhausted seek
implies pruning. All other traces abstain. The bag digest hashes the
ordered list of projected ID tuples and multiplicities using the
[canonical encoder](../bench/vldb/crj/guard_oracle/cases.py). Zero
represents an unbound projected slot. Imported costs require faithful
instrumentation. A transcript cannot expose unreported work.
