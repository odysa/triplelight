# Delaying a rank index for weighted reachability

An index can save many pair checks while losing time to construction
and updates. That happened in the [compact YAGO study](crj-contact-yago.md).
This experiment asks whether a retained search can choose a cheaper
representation online, after seeing actual work. Both new controls
require explicit opt-in. The operator handles global counts over two
independent endpoint factors and positive transitive closure.

## Which evidence transfers

`TL_CRJ=meeting` with `TL_CRJ_FACTOR=contact-retire` scans linked
groups of columns in first-contact order. Exhausting a reverse cursor
settles the unprocessed part of its column. Unlink it and credit its
distinct arrivals to the remaining open rows. If a forward cursor
exhausts, replace that row's provisional subtotal with its exact
answer, including those earlier credits exactly once. Unopened rows
already have an answer from reverse evidence.

`contact-switch` starts with the [rank index](crj-contact-mask.md)
and learns local suppressions when rank and local skips start to
alternate. In this experiment its rank directory is the expensive
structure we may create later. The triggered build and the later
decision to learn suppressions are separate.

```mermaid
flowchart TB
  subgraph Before
    M[Matched openings and unmatched probes] --> L[Linked exceptions]
    M --> R[Ranked successors]
    L --> C[Weighted count]
    R --> C
  end
  subgraph After
    A[Same opening and probe protocol] --> D{Complete first certificate}
    D -->|yes| X[Weighted count]
    D -->|no| Q{Policy}
    Q -->|Large forecast| B[Ranked successors]
    Q -->|Small forecast or delayed| P[Linked worker]
    P -->|Completed row| U{Enough visits and remaining cells}
    U -->|yes| H{Both rosters fit}
    H -->|yes| T[Transfer active columns, row credits and settled sum]
    T --> B
    H -->|no| P
    U -->|no and rows remain| P
    U -->|finished| X
    B --> X
  end
```

The coordinator owns the choice. The linked worker yields only at a
completed row and cannot request a second conversion. The shared
progress record owns its settled sum, credits and first unfinished
row. On admission, rebuild in stable group and column order from the
linked roster, drop that roster, then replay the active reverse arrival
prefixes into the rank directory. All search queues, literal hits,
outstanding reservations and immutable first labels stay in place.
An exhausted column found while initializing this suffix can credit
only the remaining rows.

The replacement reserves both rosters during construction. For $l$
active columns its static request on the measured 64-bit build is
$1280+44l+8\cdot 2^{\lceil\log_2 l\rceil}$ bytes. After dropping the
old roster, refund its charge less $16m$ bytes for the retained row
credits. The reported peak includes the overlap. Denied admission
preserves the linked roster. A later search or arithmetic failure
abandons the speculative batch, including its subtotal. These are
logical query reservations, distinct from process RSS.

## Decision rules and guarantee

After orienting the product let $m\ge n$ be its row and column counts,
$A=m+n$, $E_i$ the purchase count including list ends through row $i$,
and $V_i$ the number of explicitly visited cells. Opening work counts
in $E_0$. Let $l_i$ count the unretired, initially nonempty columns.
All quantities use distinct roots before applying their weights.

* `contact-forecast` computes $U_0$, the count outside the immutable
  first-arrival certificate. For every opened nonempty row, subtract
  the cardinalities of its disjoint direct bucket, meeting bucket and
  remaining direct singleton from the live-column count. Sum these
  differences. Choose ranking iff $U_0>A+E_0$. A smaller forecast bounds
  linked visits directly. The immutable bound can be loose when many
  negative cells retire together.
* `contact-rent` starts linked. At the first completed row $i$ with
  $V_i>A+E_i$, request conversion iff $(m-i)l_i>A+E_i$. Otherwise
  finish linked. The residual area can only shrink while the threshold
  can only increase. A full first certificate ends either policy
  before any index decision.

**Proposition.** With successful index admission and retained
deterministic cursors, delayed conversion adds at most $A+E_i+n$
linked visits before the ranked suffix. If no conversion is needed,
the entire linked arm uses at most $2A+2E+n$ visits, where $E$ is the
final number of events. The same private paired-event accounting
continues across the boundary.

**Proof.** Every row visits at most $n$ cells. Immediately before
crossing, the visits so far are at most $A+E_{i-1}$. Monotonicity
gives the first bound. With no crossing the bound is $A+E$. With a
crossing and a small suffix, each remaining cell contributes at most
one visit, so add at most $A+E_i$ more. An empty or unopened row has
no visit and cannot create a crossing.

A linked scan bypasses only cells known from first arrivals or completed
searches. A ranked skip similarly requires a current positive witness
or a closed role. Remaining unresolved pivots therefore occur in the
same order. The suffix starts at the next untouched row with the same
reverse events and reservations. A reserved later discovery still
suppresses its paired purchase, even if its reservation predates the
conversion. By induction on unresolved pivots the bought event sequence
is unchanged. Hence the existing retained-cursor bound against the
corresponding prefix oracle still applies. No new competitive ratio
for wall time follows from the visit bound.

The bound excludes a denied index request and the fallback after an
earlier allocation failure. It does not bound the cost of checking
literal intersections, the number of visits after a successful
conversion, or the relative speed of the two representations.
For a successful transfer the active roster takes linear time to
rebuild, plus reindexing previously exposed reverse evidence. Each
retained arrival is replayed at most once for this transfer.

## New adversarial controls

Use $n$ private chains $s_i\to x_i\to H\to y_j\to t_j$ sharing only
the hub and its incident spokes. The ordinary factors have masses
$1+(i\bmod 3)$ and $1+(j\bmod 5)$. Changes below apply to this one
family. Both row and column sweeps run at $n=127,1200,32768$.

| Family | Change | Exact minimum purchased events |
|---|---|---:|
| `negative` | Omit all $x_i\to H$ | $3n$ |
| `shift` | Keep only the first $\lfloor n/4\rfloor$ spokes into $H$ | $6n$ |
| `late` | Keep only the last twelve spokes into $H$ | $6n$ |
| `credit` | Disconnect the last source and first target, linking them through one private vertex | $6n+4$ |
| `anchor` | Add one source of mass three reaching only $y_0$, and delay its reverse hit with $\lfloor n/2\rfloor$ other predecessors | $6n+5$ |

For `credit` the closed column can prepay one future row whose eventual
exhaustion supersedes the payment. For `anchor` the extra probe meets
at $y_0$. The reverse traversal sees $H$ before the added predecessors,
and the unmatched source last.

**Prices.** A complete bridge on $g$ sources and $b$ targets, both
at least three, costs $3(g+b)$. Depth three everywhere suffices.
A deficient role has fewer than three events and has yet to reach
the hub. Deficient roles cannot occur on both shores. For every
deficient reverse role each opposite forward cursor needs a distinct
later arrival at its private intermediate vertex or target. These
extra events cover its deficit of at most three. The symmetric argument
covers deficient forward roles.

A disconnected source costs three events to exhaust. Omitting any
such exhaustion forces every reverse cursor to exhaust, at $4g+5$
each. This gives the first three prices, including the all-negative
case. In `credit` two isolated length-two traversals cost five apiece,
leaving a bridge of size $n-1$ on both sides. Omitting either exhaustion
forces all ordinary opposite cursors to exhaust, already more expensive.
In `anchor` the extra source likewise costs five and leaves the full
bridge. Omitting this exhaustion forces the $n-1$ ordinary reverse
cursors to exhaust. All arguments use deterministic list order,
literal meetings, positive closure and one event per list end.

## When no product can trigger delayed conversion

The following sufficient exclusion test uses no timing or sampled query
statistics. It applies to positive paths in a fixed single-predicate
relation under the actual sorted neighbor order. It assumes a retained
breadth-first search in each direction and literal meeting certificates.

Define a bipartite graph $B$ on possible source and target roles.
Discard a pair if its first arrivals hit the opposite endpoint or
equal one another. Discard pairs involving an empty list. Keep every
remaining pair that admits a literal meeting **before either direct
hit**, allowing arbitrary prefix lengths.

The graph has a simple characterization. A reachable pair without a
direct edge always qualifies after the exclusions. Every internal
vertex of a shortest positive path arrives at smaller depth than its
two endpoints, on the appropriate tapes. This includes a shortest
positive cycle back to the same term. If a direct edge exists, both
prefixes must still be in their first lists. A meeting is possible
exactly when there is an $s\to x\to t$ with $x<\min(s,t)$ in the
shared ID order. The implementation uses the ordered native IDs.

**Necessary density.** A delayed upgrade requires an induced subgraph of
$B$ with more than two edges per vertex. This concerns the linked phase
with successful admissions, before any change of representation.

**Proof.** Consider a completed linked prefix involving $m'$ row and
$n'$ column roles in its explicit calls. Write $J$ for positives with a
direct hit by the time they were decided, $N$ for negatives, and $I$
for the remaining positives. Each of the $J$ cells has its own direct
discovery token. Choose either direction if both hit. The token occurs
strictly after that role's first event because the linked scan bypasses
all three immutable first-arrival cases. Each negative removes a distinct
exhausted role and can be charged to its end event, including a column
that finished in the prelude. These are nonempty roles. End events are
distinct from direct hits. Thus $E_i\ge m'+n'+J+N$. Crossing requires
$J+N+I>m+n+E_i$, giving $I>m+n+m'+n'\ge2(m'+n')$.
Each of those $I$ cells belongs to $B$ and occurs only once.

To certify exclusion, assign each edge to one of its endpoints with
capacity two per vertex. To insert an edge, search from both endpoints
along already assigned edges to their opposite endpoints. An available
slot permits rotating assignments back to a root. Failure gives a
saturated closed set of $v$ vertices and an extra internal edge, hence
at least $2v+1$ internal edges. Passing the test suffices for exclusion.
A failure is only a candidate for further investigation. It need not
correspond to jointly obtainable prefixes, a legal SPARQL factor or an
actual upgrade.

The [scope audit](../bench/results/crj-contact/rent/scope.json) excludes
113 of 115 predicates on the compact YAGO graph, totaling 123,586 of
299,694 triples. Only 12 of those exclusions had any potential edges
after the first-arrival test. Both surviving relations, `rdfs:subClassOf`
and YAGO `neighbors`, have unique predicate populations in this graph.
Their numeric-ID counts match the counts in the independent source text.
The audit stops at the first obstruction on each. The densities concern
role pairs for a single predicate. They give no workload frequency
estimate. Computing the potential graph can itself require quadratic
space or worse than quadratic time. Only the linked threshold runs in
the online operator.

A separate oracle enumerated raw arrival prefixes on all 512 directed
three-vertex graphs with loops and on 256 more graphs with five to eight
vertices. It agreed on every potential pair. The orientation tests also
matched exhaustive row-subset deficiency checks.

## What happened on one host

The [full ledger report](../bench/results/crj-contact/rent/report.md)
separates generated adversaries from the fixed compact YAGO panel.
All controls used the same pair of release workers on a shared Darwin
arm64 host with one Rayon thread. The caps were 128 MiB query memory,
32 MiB cache, eight answer rows and 64 KiB response size.

### Generated experiments

Each of 35 fixtures used one verified V6 shared POS store. We issued
two requests per worker on each surface and requested sweep. The
one-cell exception with 32,768 roots on both shores repeated with
`project-carry`. Both readers bought 196,604 events. Direct seek used
196,604 seeks. Projection substituted 65,278 frame advances for seeks,
with 126 gap and 126 shared projections and no fallback. The first
verifier had conflated reader actions with the logical events. The
corrected verifier checks all physical counts within each reader and
logical work across both, using the unchanged 1,152 requests.

Each arm made 288 attempts with a two-second deadline. Linked
retirement timed out 40 times, all on the largest `credit`, `shift`,
`anchor`, private bridge and alternation families. The other three
arms completed every request with exact typed agreement. The delayed
policy recovered all 40 but was slower than immediate ranking on
82 of 144 embedded and 85 of 144 HTTP requests. On the largest
`credit` product in row order, delayed conversion followed row nine
and visited 360,421 cells. Immediate ranking visited 131,062. Both
bought 327,680 events against the exact optimum of 196,612. On the
largest `late` case the residual-area guard kept the linked worker,
visiting 410,864 cells against 94,529 under immediate ranking.
These are products of over one billion candidate cells on generated
graphs. They are distinct from billion-triple stores.

The unit pressure probe on the smaller private bridge declined
conversion at 112,108 bytes and still produced the full count using
16,129 visits. Removing one byte caused refusal after 1,027 events.
At 120,300 bytes, the admitted but limited index visited 8,879 cells
instead of 1,379 at the unrestricted unit budget. The first structural
gate rejected a cycle between the linked and ranked workers. The
measured revision gives the transition to their common coordinator.

### Frozen YAGO questions

We reused all [92 labels and independent targets](crj-contact-yago.md).
This is a training replay of known questions. Every control completed
all 74 originals. Of 2,944 diagnostic attempts, 2,912 agreed with
the typed targets. All 32 memory failures involved `zone-01-star`,
outside positive factor dispatch. Forecast selected ranking on 38 of
81 eligible labels in each orientation. Delayed conversion stayed
linked for all 81. The original 72 eligible labels used 35,373 linked,
24,459 forecast and 11,862 immediate explicit visits in row order.
Delayed conversion kept the 2,810,932-byte linked peak against
4,128,628 bytes under forecast or immediate ranking.

All 15,552 mirrored warm requests including warmups agreed with their
targets at a five-second deadline. On the original labels, delayed
versus linked p99 in row order was 25.363 versus 24.552 ms embedded
and 25.434 versus 25.493 ms HTTP. The per-block geometric ratios
of linked over delayed were 1.289 and 0.747 embedded, 1.196 and 0.942
HTTP. On the HTTP column sweep delayed lost 120 of 144 label-blocks
despite unchanged logical work. The shared local host and unstable
block ordering limit conclusions about latency. Fresh workers did
not imply cold filesystem caches. These experiments support leaving
all new controls off by default.

### Degree products after the scope screen

After seeing the screen, we added eight queries on the only two
surviving predicates. For each predicate $p$ use one independent
incident edge per endpoint and test `?s p+ ?t`. Either endpoint can
be the subject (`out`) or object (`in`) of its edge. This gives all
four combinations. The target comes from full positive closure in the
source text weighted by the two endpoint degrees. The graph of possible
meetings instead used the native ordered integer dump.

At 128 MiB 192 of 256 diagnostic calls completed and agreed with the
typed references. Every `subClassOf-out-out` and `subClassOf-out-in`
call exhausted its budget. None of the successful delayed queries
converted. All `subClassOf-in-out` calls completed on **5,412,080,210
distinct candidate pairs**. Linked row order visited 53,478
explicitly, paid 2,411,736 events and returned 1,984,959 witnesses
for 482,924 distinct positive pairs. Reversing the two degree directions
retains the same rectangle size but changes both query and price.
The charge reached 90,508,260 bytes for the linked success. The failed
opposite orientation logged 118,338,376 bytes in the path operator
before it could no longer grow. The query cap also covers the endpoint
producer. None of those partial paths is a count.

We repeated exactly the 64 failures on the same worker revision with
a 256 MiB cap. The original failures remain in the 128 MiB panel.
Of those repeats 63 returned the reference count. The first HTTP
delayed row sweep on `subClassOf-out-in` timed out with status 503 at
5.002 s. Its next request passed. The 15 completed delayed attempts
all kept the linked representation, while all 16 forecast attempts
chose the index. Linked row sweeps paid 7,103,362 events for
`subClassOf-out-out` and 7,394,258 for `subClassOf-out-in`. Their path
peaks reached 196,446,000 and 172,864,328 bytes respectively. Both
costs motivate reducing the lifetime of row-specific traversal state.

## Reproduction

Use Python 3.11 or newer from this repository root for the offline audit.

```sh
c=bench/vldb/crj
p=bench/results/crj-contact/rent
python3 -B -m unittest discover -s "$c" -p 'test_contact*.py'
python3 -B "$c/contact_rent_report.py" "$p" | cmp - "$p/report.md"
```

Use the [compact YAGO reproduction procedure](crj-contact-yago.md#reproduction)
for the base (`$FRESH/base`), exact targets (`$WORK/inputs`) and build
commands. For the worker substitute `SRC` at
`038d5c59df40317ec46ff2033f2771e80a9a4e75`, available on
`codex/vldb-contact-rent-measured`. Set `WORK` to a fresh absolute path.
Keep the downloaded data and raw build files private. The subset
derives from [YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5)
by the YAGO team at Télécom Paris, under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
See [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

Run all drivers from the evidence tree with a clean environment. The
worker path refers to the separate pair of release builds.

```sh
release="$WORK/release"
python3 -B "$c/contact_rent_yago.py" capture "$WORK/real" --release "$release" --inputs "$WORK/inputs"
python3 -B "$c/contact_rent_yago.py" time "$WORK/real" --release "$release" --inputs "$WORK/inputs"
python3 -B "$c/contact_rent_yago.py" verify "$WORK/real"
python3 -B "$c/contact_rent.py" capture "$release" "$WORK/grid"
python3 -B "$c/contact_rent.py" pack "$WORK/grid" "$WORK/grid.json.gz"
python3 -B "$c/contact_rent_scope.py" "$FRESH/base" | cmp - "$p/scope.json"
python3 -B "$c/contact_rent_edges.py" capture "$release" "$WORK/inputs" "$WORK/degrees"
python3 -B "$c/contact_rent_edges.py" pack "$WORK/degrees" "$WORK/degrees.json.gz"
python3 -B "$c/contact_rent_edges.py" capture --retry "$release" "$WORK/inputs" "$WORK/retry"
python3 -B "$c/contact_rent_edges.py" pack "$WORK/retry" "$WORK/retry.json.gz"
```

The follow-up takes the original 128 MiB failure set from the published
archive so resource differences on another host cannot silently change
the chosen questions. New clocks and all failures remain in the local
run directories. The experiment has no default dispatch path.
