# TripleLight: Eliminating Redundancy in RDF Storage and Query Execution

## Abstract

An RDF engine may store the same subject twice, construct many bindings
with the same endpoints, and search the same adjacency lists for each
binding. Removing one copy can make the next operation more expensive.
TripleLight studies these tradeoffs in a Rust SPARQL engine with ordered
disk indexes. A logical index can refer to checked regions of another
index. We bound how many directory states are necessary when some
reverse lists must finish after a bounded read. A join can operate on
packed projections and pass endpoint
multiplicities to a competitive reachability join (CRJ). CRJ shares
resumable searches and can count a set of certified pairs without listing
them. We give an exact offline comparator, specialize a known covering
guarantee to cursor events and analyze how to preserve multiplicity under
overlapping certificates. On a generated graph, sharing saved 7.97 MB
over an adaptive local layout while increasing first-request HTTP read
volume. On a 1.25-billion-triple graph, just ten of 2,658 WDBench
queries reached the observed bound-pair operator. For those ten, meeting
search used 666,578 events against an exact minimum of 409,593 for the
same searches. Under fixed output and execution limits, both full
sweeps returned 1,211 complete typed answers. A separate intervention on
the producer recovered four of fifteen selected queries. These results
isolate several ways to reduce work and show why fewer stored bytes,
fewer events and faster completion can diverge.

## 1. Introduction

An analyst counts owner–name combinations for pairs of records
connected by a path. Both records must pass local filters. Each source
may have several owners, each target several names. Extra paths add
no weight. The engine can reuse sorted subjects across indexes,
endpoints across bindings and searches across endpoint pairs. Each
choice has a cost. Sharing a list may add a reverse read. Collapsing
repeated endpoints can lose multiplicity. Keeping every search alive
can exhaust the memory saved by the join.

Our question is how much of this repeated representation and work a
single RDF engine can remove while preserving the answer. Consider the
measured [four-order store](../../bench/results/vldb-wave48/import.json)
for 1,253,567,798 triples. The predicate–object–subject (POS) file
occupies 4,723,253,938 of 26,451,598,094 bytes. Even a hypothetical
zero-byte POS would leave 17.333 bytes per triple. A target of 12 bytes
per triple would still require removing 6,685,530,580 bytes elsewhere.
Likewise, a faster search alone cannot rescue a query that exhausts
memory producing the search requests.

TripleLight studies three contributions together.

1. **Shared physical representation.** A builder derives POS ranks by
   stable scatter. Where consecutive rows already exist in another
   order, a logical frame can name their location. The reader exposes
   the same ordered relations as an independent index. To examine
   the limit of sharing, we bound the directory needed to answer a
   fraction of reverse queries with little access to a single payload.
2. **Compressed and factorized execution.** A consumer can intersect
   representations of sorted ID sets, preserve the witness count at
   each endpoint and defer row construction. The distinction between
   filtering a bag and counting its independent factors determines the
   work that can be omitted.
3. **Competitive reachability joins.** A physical path operator keeps
   progress per source and target. Dynamic groups of positive witnesses
   settle an implicit product without counting overlapping walks twice.
   Independent replay prices work against exact certificates and exposes
   the cost of restricted labels, replay and scheduling.

We measure adjacent stages together where possible. A full-pipeline
comparison on the billion-triple graph remains open.

## 2. A query and its representations

Consider the following [query](example/weighted.rq) over a
[25-triple graph](example/graph.nt). Its last pattern requires at least
one edge of a single predicate.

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

Drop the `urn:` prefix in the discussion. POS supplies a sorted subject
list for each fixed predicate and object. Intersecting the first three
lists retains $s_1,s_2$ and drops $s_3$, which lacks the second property.
The fourth gives $t_1,t_2$. Each source has respectively two and one
left witnesses. The target multiplicities are three and one. The product
contains twelve bindings and only four distinct path demands.

**Figure 1. Two levels of multiplicity.** Both $h$ and $k$ witness
$(s_1,t_1)$. Its six bindings contribute six to the count. The edge
from excluded $s_3$ remains visible to reverse searches.

```mermaid
flowchart LR
    S1["s1 · weight 2"] --> H["h"]
    S1 --> K["k"]
    S2["s2 · weight 1"] --> H
    H --> T1["t1 · weight 3"]
    K --> T1
    K --> T2["t2 · weight 1"]
    S3["s3 · filtered"] --> T1
```

In target order $t_1,t_2$ the rows of the contribution matrix are $(6,2)$ and $(3,0)$.
The answer is 11. Replacing the aggregate by `SELECT ?s ?t` returns
eleven rows, with repetitions. Omitting the two local witness patterns
gives a count of three. Dropping the second and third restrictions as
well gives four because $s_3$ can then participate. The
[worked check](example/check.py) independently enumerates the bindings,
computes positive transitive closure and replays the reference schedules
using lexicographic ID order. This tiny example tests semantics and event
accounting. It is too small to predict the behavior of compressed frames.

### 2.1 Physical boundaries

TripleLight uses integer term identifiers scoped to a snapshot. Let SPO,
OSP, PSO and POS denote the four lexicographic orders of subject,
predicate and object in our disk configuration. POS supports both the
initial subject filters and a reverse lookup of predecessors. PSO serves
a forward lookup of successors. The same subject and a fixed predicate
also determine a prefix of SPO. Each operator must respect the active
graph, comparator and visible snapshot. IDs alone have no meaning across
independently built dictionaries.

**Figure 2. Paths through the engine.** The upper path describes the
work under study in an explicit plan. Other existing plans already fuse
some joins and aggregates. In the lower path the dashed links identify
the general composition still to measure. Solid links identify implemented
interfaces, including opt-in prototypes detailed below.

```mermaid
flowchart TB
    subgraph Before["Explicit plan"]
      A["Independent index frames"] --> B["Decode ordered IDs"]
      B --> C["Binding rows"] --> D["Closure filter"] --> E["Count or project"]
    end
    subgraph After["Plans sharing an ordered snapshot"]
      F["Local POS or checked OSP interval"] --> G["POS and PSO access"]
      G --> H["Packed projections"]
      G --> I["Two unary factors"]
      H -.-> J["Weighted local joins"]
      I --> K["Competitive reachability join"]
      J -.-> K
      G --> K
      L["Explicit demands"] --> K
      K --> M["Stable row replay or weighted count"]
    end
```

The [builder](../../crates/triplelight-storage/src/external_build/mod.rs)
and [reader](../../crates/triplelight-storage/src/disk_index/mod.rs)
interpret bytes. The [count dispatch](../../crates/triplelight-exec/src/agg/count.rs)
chooses a producer. The [path operator](../../crates/triplelight-exec/src/path/crj.rs)
accepts pairs or [two factors](../../crates/triplelight-exec/src/path/crj/rectangle.rs).
At `897c25df` the
[rectangle recognizer](../../crates/triplelight-exec/src/path/source/factors.rs)
requires two unary triple patterns, two distinct endpoint slots, a known
single-predicate positive closure, one empty seed and an ungrouped
non-distinct `COUNT(*)`. It recognizes the final simplified example.
The richer example exercises the weighted reference algorithm.
Its full fused route is outside that revision.
The [packed join prototype](../packed-joint-gcp.md) has its own measured
revision. Operator dispatch must be checked separately.

## 3. Sharing an ordered relation

### 3.1 Construction and reconstruction

We use [The Ring's stable sorting identity](https://doi.org/10.1145/3644824),
Lemma 3.5. In OSP order all triples of a predicate $p$ occur in nondecreasing
$(o,s)$ order. Restricting POS to $p$ gives exactly that sequence.
Let $b_p$ be the number of triples whose predicate precedes $p$.
PSO supplies predicate counts and hence these starting ranks.
For each triple in a sequential OSP scan, assign the next POS rank
$b_p+c_p$ and increment $c_p$, initially zero. The resulting intervals
are disjoint, exhaust the output and preserve the order within each
predicate. This proves equivalence to an independent POS sort on the
deduplicated relation.

Every frame has 256 rows except possibly the last in logical order.
A frame can finish earlier than one with a lower logical number. The directory associates physical payloads
with logical positions. The [initial shared layout](../shared-permutation-storage.md)
replaces a frame by a 22-byte reference when its rows form one consecutive
source interval in the required order. Such an interval spans at most
two OSP frames. The reader checks both applicable source lengths and
checksums, extracts the interval and permutes its columns. It never
follows a second reference. Other frames remain local. A staging estimate
can force a return to ordinary sorting before POS construction starts.
Graph-first quad indexes keep their existing construction.

Consecutive storage is sufficient, but a different predicate can
interrupt a useful interval. For a single-predicate output block, retain
the first and last source ranks and filter the interval by predicate.
All required rows and only those rows survive by the same order argument.
A second [layout experiment](../shared-layout-study.md) studies this
and partial references. A price model for a candidate of size $s$ with
$d$ additional donor bytes per miss and $r$ modeled misses per thousand
frames is $1000s+r(s+d)$. Comparing with a local frame of size $L$
at $r=1000$ implies $s+d\le 2L-s$. This inequality bounds modeled
requests. Read-ahead, an already-resident donor or several accesses to
the same frame can change device traffic.

The [capped writer](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/pos-call-study.md) minimizes the sum of
$2s+d$ under a donor call limit for one uncached pass. Each frame
may borrow one or two intervals. Merging them saves a call but reads
the intervening gap.

### 3.2 Adaptive frame encoding

A column may use the existing packed deltas or offsets, gaps with
absolute restarts, or local dictionary ordinals where allowed.
For $n$ rows and width $w$, write $P(n,w)=\lceil nw/8\rceil$.
With $r$ restarts, the gap payload costs $1+9r+P(n,w)$ bytes.
A negative difference or one wider than the selected width starts a
new run. For $d$ local symbols the dictionary payload costs
$2+P(d,w)+P(n,\lceil\log_2 d\rceil)$. A large alphabet can make that
more expensive than plain packed offsets.

The [adaptive writer](../../bench/vldb/adaptive_frames.md) uses a small
sample to skip unlikely candidates, then prices the admitted encodings
exactly. The old lane remains available. For a fixed row order, frame
partition, unchanged directory and local encoding, this bounds the
chosen payload by the old one. Skipping a good candidate can forgo a
saving. Testing a losing candidate can still use CPU. A byte-compatible
packing change consequently needs a separate control. The storage
argument says nothing about the cost of recovering one particular ID.

### 3.3 How much can a reverse directory answer?

Consider replacing all four orders by one payload and navigation
data. A reverse lookup for the example returns the sources of an
edge into a fixed target. If a directory can answer every such
lookup without a payload read, it already encodes the relation.
What if only some answers need to be cheap?

Fix one predicate and $m$ targets. Give target $j$ exactly $a_j$
neighbors from a public universe of $u$ sources. Allow all choices
independently, with unused IDs permitted. The full sorted list has
$C_j=\binom{u}{a_j}$ possible values. Give a deterministic reader
the degrees and a state from a directory with $D$ possible states.
Include all graph-dependent information available before reading
the payload, including a warm cache if present. Start each query
in that state. Count all bits returned by payload probes, allowing
adaptive addresses and unlimited local computation. Each probe
specifies its length before the reply. Charge any graph-dependent
metadata or termination signal as state or reply bits.

With no payload reads, a set $S$ of queries is answerable from
the state alone. Those lists are fixed across its compatible graphs.
For public nonnegative weights $w_j$ summing to one, requiring at
least mass $q\in[0,1]$ on every graph gives the exact minimum

$$
D_0=\min_{S:\,\sum_{j\in S}w_j\ge q}\prod_{j\in S}C_j .
$$

Indeed each state covers at most $\prod_j C_j/D_0$ graphs. Storing
the list ranks of a minimizing subset attains this bound on states.
A forward store can separately supply the remaining answers.

Once a read is allowed, even the identity of a fast query can
depend on its result. Take twelve targets with one neighbor apiece
among three sources. Two directory bits identify the most frequent
source. Store each edge in a three-bit column and test the bit for
that source. At least four lists finish with one bit. Conversely, if
the directory must name four fast columns in advance, each admits at
most two possible answers per state. Covering all graphs then needs
at least $(3/2)^4>4$ states.

**Adaptive access bound.** Let $C_j=C>B=2^b$ for $b\ge1$ and
require at least $t$ fast columns on every graph, each reading at
most $b$ bits. Set $L=C-B+1$ and define

$$
A_f=B^f\!\sum_{i=\max(0,t-f)}^{m-f}
\binom{m-f}{i}(B-1)^i L^{m-f-i}.
$$

For $A=\max_{0\le f\le m} A_f$ the minimum number of states lies
between $C^m/A$ and $\lceil(C^m/A)(1+m\ln C)\rceil$.

**Proof.** In one state suppose $f$ columns always finish fast.
Their decision trees each admit at most $B$ answers. For every
other column at least one depth-$b$ string continues, leaving at
most $B-1$ fast answers. Enlarge each set of fast values to its
limit. All $f$ forced values and at least $t-f$ others must lie in
their sets. This counts at most $A_f$ graphs.

Conversely take the first $f$ columns as forced for a maximizing
$f$. Use initial intervals of ranks for the sets. Independently
rotating each interval modulo $C$ produces translates of a region
of size $A$. By averaging, a [greedy translate](https://arxiv.org/pdf/0910.3815#page=4)
covers at least fraction $A/C^m$ of the remainder per step, proving
the upper bound. Store the translate index in the directory.
Relative to that translate, a $b$-bit field holds each literal or,
on a flexible column, one reserved miss code. A miss reads earlier
tags to locate its digit in a sequence of $m-t$ base-$L$ residuals.

The payload can depend on the directory. At fixed $C,b$ and
$t/m\ge1-1/B$, [both together](directory-rate.md) take
$m\log_2 C+O(\log m)$ bits, excluding public tables. Lower fast
fractions can cost more when the directory must be minimal.
With three possible ranks and one-third fast on one bit, every
sublinear directory forces total space of at least $5m/3-o(m)$
bits, above $m\log_2 3$. The [proof](directory-joint.md) groups
queries by the first address. If $k$ queries finish on the same
bit value, that bit can trigger only when all $k$ ranks agree with
their specified answers. Sharing an address can therefore make
the bit less informative. An equality mask for a most frequent
rank and a bit per exception attain the bound up to rounding.

With 82 ternary answers, 28 required fast and three directory
states, marking every mode occurrence needs 135 payload bits.
The [finite code](directory-modal.md) hides a match on selected
inputs to reuse smaller masks' spare codes, reaching the 134-bit
minimum even with a [fourth state](directory-four.md) allowed.

## 4. Executing on projections and factors

### 4.1 Representation-aware intersection

A prefix of two constants identifies a set of trailing IDs in an
ordered RDF graph. Construct a projection only from the complete,
checked range of that prefix. Packed words represent dense portions.
Runs represent sparse intervals. On aligned dense words, intersection
is bitwise AND followed by population count or ordered extraction of
set bits. With sparse arguments, skip to the next common range before
applying the dense masks. A partial boundary frame may still require
decoding. In this paper *compressed execution* identifies an operation
and the bytes it avoids expanding. It does not imply a query without
decoding.

The [projection prototype](https://github.com/odysa/triplelight/blob/a3355c414d33707af89d88dd52d65820e8cde149/crates/triplelight-storage/src/disk_index/packed.rs)
can construct a projection from ordinary decoded access or read selected
packed frames directly. A resident projection is scoped to an immutable
index and an exact prefix. Its memory comes from that index's cache
budget. Other queries can reuse the posting. Intersections and complete
query answers are outside this cache. Capacity pressure, a short list or
a format lacking the direct operation may return the computation to
ordinary cursors. Thus the first read, repeated accesses and a query
without reusable prefixes require separate measurements.

Resuming a path offers a different opportunity. A suspended search
remembers the previous triple and its position. In a checked resident
frame, a matching position and an immediate successor with the same
prefix identify the next neighbor. A successor with a different
prefix proves the list ended. An unavailable successor requires a
general seek. The [frame experiment](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/crj-frames.md) also
substitutes direct packed access after a confirmed continuation. Either
representation must preserve the cursor's event order.

### 4.2 Factorization under bag semantics

Let $A_s$ count local solutions binding source $s$ with multiplicity,
and $B_t$ those binding target $t$. Assume the factors share no
variables and the only condition between them is the closure. If
$R_p(s,t)$ denotes positive reachability under $p$, then

$$
  Q=\sum_{s\in S}\sum_{t\in T} A_s B_t\, [R_p(s,t)] .
$$

For each pair, every source solution combines with every target
solution. The path has one Boolean value for this pair irrespective of
the number of walks. Partitioning the joined bag by endpoint pair proves
the formula. In the example the three source filters reduce the domain,
and local degrees give the weights. An exact degree of zero eliminates a
mandatory branch. In an independent optional branch the unmatched parent
survives once. Correlated variables, filters that inspect omitted columns,
grouping or duplicate elimination require a separate proof. Replacing
`?r` by `?l` in the example would create an equality across factors and
invalidate the product.

The same principle applies without paths. For independent star branches
the count at a center is the product of their degrees. In a tree, sum a
child's surviving multiplicities over its join keys, then multiply
independent child totals at the parent. A cycle can break that
independence. For instance, two identical arms sharing their endpoints
with $k$ possible middle vertices contribute $k^2$ ordered choices,
including the diagonal, only if their remaining constraints are
independent. The [cyclic-join study](../perf-vldb-wave80.md) tests this
case and replay of an independent suffix. Explicit projection must
still emit every requested occurrence. Counts use checked arithmetic.
A speculative shortcut may decline before publication. The ordinary
plan can subsequently hit its own limits.

### 4.3 Physical policy and resource limits

A choice of representation needs an estimate of both construction
and use. For $n$ expected probes, a projection with startup cost $b$
and per-use cost $c$ improves on direct probes of cost $d$ only when
$b < n(d-c)$. This inequality gives a break-even estimate.
It still needs calibration. Cache eviction, donor reads and output
order can alter every term. On a closure, the distribution across roots matters
as much as the number of rows.

The [experimental rectangle selector](../../crates/triplelight-exec/src/path/crj/rectangle.rs)
uses axis sizes, budget estimates and the requested cursor cap to choose
among retirement, limited witnesses, matching and strips. A requested
strip cap precludes retaining the full matching probe set. Reservations
cover query-local structures and temporary overlap during growth.
Cancellation and storage errors propagate. A budget refusal discards
speculative results before fallback. Resident indexes, other operators,
allocator overhead and cgroup charges require separate observation.
This local policy has no general optimality guarantee.

## 5. Competitive reachability joins

A CRJ consumes either a stream of bindings or two independent factors.
For the stream, it can memoize one decision per distinct ordered pair.
The output retains the original rows whose decision was positive,
including hidden columns, repetitions and any required order. The
product case has no reason to construct every candidate row. Its
central operation is to find one column still lacking a proof or
certify all remaining columns together.

### 5.1 Model and comparator

Fix an immutable snapshot, active graph, predicate, orientation and
adjacency order. Each distinct source owns a deterministic forward BFS
and each distinct target a separate reverse BFS. An inverse link swaps
directions. The roles of an identical ID remain distinct. Initializing
a queue with the root costs zero traversal events. A step returns a
neighbor, including a repeated discovery, or certifies the end of one
adjacency list. An empty list costs one step. A cursor may pause inside
a list. Each vertex is expanded at most once per cursor. A positive
return to the root is recorded even though it causes no second
expansion.

A direct discovery proves a positive. Exhausting a traversal without
the requested endpoint proves a negative. A forward and a reverse
arrival at the same vertex can also prove a positive by concatenation.
Two untouched seeds cannot establish a nonempty cycle. For two variable
endpoints the zero-hop identity under star requires membership in the
active graph. Resolve this identity before using absence of the
predicate. These free facts are outside the event count. Constants,
sequences and alternatives may have different
[SPARQL semantics](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns).
The weighted counter here uses positive closure.

For each distinct demand $(s,t)$, let $C_{st}(i,j)$ mean that the
prefixes of lengths $i,j$ decide its answer, positive or negative.
A certificate family $C$ is fixed before comparing work. Each predicate
is monotone in both coordinates and either exhausted traversal suffices.
The offline comparator knows all certificates and pays once per
retained prefix. For the distinct demand relation $D$ it pays

$$
  \mathrm{OPT}_C=
  \min_{x,y\ge0}\left\{\sum_s x_s+\sum_t y_t
  \mid C_{st}(x_s,y_t)\ \text{for all } (s,t)\in D\right\},
$$

where lengths are integers. For two factors, $D=S\times T$ even when
the algorithm inspects only a few cells. The comparator may allocate
all its work to one role. It cannot reorder neighbors, borrow a
precomputed reachability index, change the upstream join or substitute
a different proof rule.

### 5.2 Paired scheduling

```text
Apply free decisions.
While a demand lacks a certificate:
    Choose a currently undecided pair (s,t).
    Advance the forward cursor of s by one event.
    Advance the reverse cursor of t by one event.
    Update certificates for the retained prefixes.
Replay qualifying rows or return the weighted count.
```

**Proposition 1 (retained work).** With unit events and retained
deterministic prefixes, every completed schedule above has
$\mathrm{OPT}_C\le W\le2\mathrm{OPT}_C$.

**Proof.** Fix an optimal length vector $u$ over both roles. At current
lengths $z$ the deficit is $\sum_v\max(0,u_v-z_v)$. If both selected
lengths were at least their optimal lengths, monotonicity would
already decide the pair. Each round decreases the integer deficit
by at least one at cost two. The initial deficit is
$\mathrm{OPT}_C$. The final lengths themselves are feasible, proving
the lower inequality. A single pair resolved on either first step
attains two. This is the unit-cost, two-coordinate specialization of
[Koufogiannakis and Young's covering analysis](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf).

Both steps matter. With $n$ sources with empty outgoing lists and one
target with an empty incoming list, skipping the second step after a
negative costs $n$ events. One reverse event suffices offline.
Lazy propagation is valid if every pivot rechecks existing certificates
before starting another round. Stale concurrent decisions and advancing
by a full block against a single-event oracle invalidate this reasoning.
The guarantee counts neither candidate generation nor CPU, memory,
physical I/O or elapsed time.

On Figure 1, take source-major demand order and lexicographic neighbor
order. Meeting search spends one round on each of the first three pairs,
then four rounds on the negative $(s_2,t_2)$. The total is 14 events.
The allocation $(x_1,x_2,y_1,y_2)=(1,1,1,5)$ costs eight. Its first
three events at $h$ prove both positives into $t_1$. The reverse
search from $t_2$ discovers $s_1$ and exhausts without $s_2$.
Either negative proof needs five events on one root. The two positives
not incident to that root need at least three events because neither is
a direct edge and the first two steps of any one relevant cursor cannot
discover the opposite endpoint. Eight is therefore optimal. Under
direct discovery and exhaustion alone, the paired schedule uses 22 and
the optimum is eleven. A change of proof rule changes both quantities.

### 5.3 Counting through overlapping witnesses

For each role keep its first $\ell$ distinct arrivals outside the
original union of endpoints. Their order is fixed. A shared external
label proves a positive. A missing label leaves the question open.
An optional matching phase zips distinct keys and resolves those pivots
first. It retains the purchased prefixes and contributes zero to the
answer. Its purpose is to expose useful witnesses on both axes before
choosing which cells to inspect.

**Algorithm 1. Weighted residual count.** For a source $s$, maintain
a set $P$ of live columns still unpaid in this row and its total
weight. A retired column has already accounted for its remaining
positive cells. Group $P$ by exact label set.

1. If every column in $P$ shares a label with $s$, add
   $A_s\sum_{t\in P} B_t$ and end the row.
2. Otherwise remove one disjoint column $t$ from $P$ before its label
   set can change. Recheck existing proofs and use paired steps only
   while undecided.
3. If the reverse cursor exhausted, use its distinct arrivals to count
   matching sources from the current row onward. Retire $t$. Otherwise
   pay $A_sB_t$ for a positive and set the surviving column aside.
4. If the forward cursor exhausted, count its arrivals only in $P$
   and end this row. Otherwise resume step 1. Restore the set-aside
   columns with their final labels before the next row.

**Proposition 2 (accounting).** For $\ell\le2$, the algorithm counts
the independent product exactly, using at most $2\mathrm{OPT}_{C_\ell}$
events. Given $L$ input occurrences, expected constant-time dictionary
operations and unit-cost cursor events and checked word arithmetic,
the reference algorithm needs $O(L+W)$ expected work and space.

**Proof.** Removing a column separates its current cell from every
other payment this row. Reverse retirement precedes forward exhaustion
even if both occur together. A surviving column is absent from $P$
until the next row. The bulk payment ranges over columns, so a column
sharing two labels contributes only once. These rules partition all
positive cells. Every charged pivot, including a matching probe, begins
uncertified under the same fixed rule, so Proposition 1 applies.

It remains to find a disjoint column without scanning $P$. An empty
label set always qualifies. Three distinct singleton labels suffice
to find an unblocked one if there are at least three. Represent distinct
two-label groups by edges between labels. A vertex of degree at least
three outside the row labels has a disjoint incident edge among any
three neighbors. Checking at most three such vertices suffices. If all
are blocked, each remaining vertex has degree at most two. The two row
labels can block at most four light edges. Inspecting five, or all if
fewer, suffices. Lists with removal handles update only a constant
number of incidences at each degree transition. This specializes
[dynamic hitting-set kernels](https://link.springer.com/article/10.1007/s00453-022-00986-0).

Each disjoint pivot can be charged to a direct endpoint arrival, a
new exterior arrival, or a final list end retiring a row or column.
A direct arrival identifies one pair. A new exterior arrival changes
one pivot. Each exhaustion scan occurs at most once per cursor.
The initial probes and at most one bulk payment per row add $O(L)$.
The [full accounting](../crj-bounded-meet.md) also treats free
identities, larger fixed limits and counterexamples. The bound does
not include building the factors or emitting all qualifying rows.

In the worked example, matching-first with one or two exterior labels
spends twelve events and pays nine of the eleven occurrences by group.
A fixed label limit can miss every useful witness. Give each
root $\ell$ private arrivals before a common external hub, followed by
an arbitrarily long tail before any direct arrival. A full meeting can
use the hub as soon as it appears. The restricted family must continue.
There is no constant conversion from this restricted optimum to the
unrestricted meeting optimum.

### 5.4 The costs of sharing and replay

An event delivered to a root and a lookup of an adjacency entry are
different units. Fix a cache scoped to one graph, predicate and query.
An oriented vertex and its previous neighbor, or a start marker, identify
an immutable next neighbor or list end. With no eviction, several
cursors can use this cell. Write $P_v(z_v)$ for the cells needed by
root $v$ up to length $z_v$. Replacing the sum of prefix lengths in
the comparator by $|\bigcup_v P_v(z_v)|$ defines $U^*$.

A [cache-aware schedule](../crj-posting-oracle.md) first delivers
available cached events, checking proofs after each step. Only when
both fronts miss does it buy both cells. At each purchase, any feasible
allocation needs at least one longer prefix at the selected roots,
hence at least one of these two cells. The two roles have separate
namespaces. The purchased pairs are disjoint, so the policy buys at
most $2U^*$ cells. This proof allows the same cell to be delivered
many times. It assumes no stale purchases or eviction. We measure
lookup count and delivery count separately.

A second resource is the number of live searches. For an independent
product, keep $K-1$ columns and stream one row at a time, where $K\ge2$.
Choose the smaller distinct factor as columns and transpose directions
if needed. Split it into $q$ strips, each of width at most $K-1$.
Use the original endpoint union for exterior labels in every strip.
If a global optimum spends $U_c$ on columns and $U_r$ on rows, the
[strip policy](../crj-strips.md) spends at most $2(U_c+qU_r)$ events.
Restrict that optimum to each strip and apply Proposition 1. Each
column is charged once and each row at most $q$ times. A cursor cap
alone cannot prevent one traversal from visiting the whole graph.

A third resource is the number of retained **events**. For this model,
every request in a fixed stream must have a live certificate when
served. Prior verdicts cannot replace current evidence. Truncating a
prefix is free and reloading each discarded event costs one. From an
empty state $z^0$, offline service with capacity $h$ costs

$$
  D_h=\min_{z^1,\ldots,z^n}
   \sum_{i=1}^n\sum_v (z^i_v-z^{i-1}_v)_+ ,
   \qquad \sum_v z^i_v\le h ,
$$

where $z^i$ certifies request $i$. Between states, truncate before
growing. This attains the transition charge without excess capacity.

**Proposition 3 (replay with extra capacity).** Let $p=\lfloor K/2\rfloor$
with $K$ live event slots. If $D_h$ is finite and $1\le h\le p$, a
paired scheduler that clears state after $p$ resident rounds upon the
next failed test has $W\le 2pD_h/(p+1-h)$.

**Proof.** A failure at lengths $i,j$ implies that any certificate
needs the next event of at least one of the two prefixes. Within a
phase the charged pairs involve distinct such tokens. The failure
triggering a reset adds another disjoint pair. Thus offline service
through that boundary has required $p+1$ distinct tokens in this
phase. A fresh phase cannot fail again on the same request under
the feasibility promise. After the first boundary, count only new
purchases strictly after the preceding boundary's service. At most
$h$ tokens were live then. For $m$ resets and $d$ final paired rounds,
$D_h\ge m(p+1-h)+d$ by charging the first boundary $p+1$, later
boundaries $p+1-h$ and the last phase at least $(d-h)_+$. With no
reset use $D_h\ge d$. The online cost $2mp+2d$ gives the result.

The [bounded reference algorithms](../crj-eviction.md) also maintain
a sparse matching and an alternating forest of necessary token pairs
to handle equal event capacities. Their unit estimates exclude the
metadata, output, input relation, cache and CPU time for undoing
events. They are simulations. They supply no native process-memory bound.

### 5.5 Trading a small capacity increase for less replay

Proposition 3 requires at least twice the comparison capacity. We next give a
direct integer controller for $h<K$. A token names a role, root and
event position. Give every token a height $z_i$, initially zero,
and write

$$
  m=1+\left\lfloor\frac{2h}{K+1-h}\right\rfloor,\quad
  L=m+2,\quad B=hL,\quad b=1+\lfloor B/m\rfloor .
$$

A threshold $t\in\{1,\ldots,m\}$ selects forward tokens of height at
least $t$ and reverse tokens of height at least $m+1-t$. These sets
are prefixes. Each token belongs to $z_i$ thresholds. When the total
height $M$ is at most $B$, average occupancy is at most $B/m<K+1$,
so some threshold fits.

Start at $t=1$ and scan upward. On failure, raise the two next tokens
by one. Their old heights sum to at most $m-1$. Since each is the
first excluded token of its root, the increase preserves prefix
order. If $M>B$, lower every positive height by one and reverse the
scan, restarting at the new extreme. Since each height is at most
$m$, at least $b$ tokens must be positive then. The decrease therefore
covers the overflow of at most two. Otherwise continue from the same
threshold. Between lowerings every rejected threshold stays too
large. Move to the first fitting set, truncating before extending.
Only this set is materialized.

**Proposition 4 (threshold sweep).** If $D_h$ is finite, the controller
uses $O(hL)$ additional words excluding output and buys at most

$$
  W\le\left(1+\frac{2(K-2)}{b+2}\right)m(m+2)D_h .
$$

**Proof.** Let $a_i$ indicate the offline tokens live for this request.
Hold them fixed across all retries. Use the nonnegative potential

$$
  \Phi=\sum_i[z_i(z_i+1)-2La_i z_i+L(L-1)a_i].
$$

For $a_i=1$ the summand is $(L-z_i)(L-1-z_i)$. Raising the two tokens
changes $\Phi$ by at most $2(m+1)-2L=-2$ since offline holds at least
one. A lowering changes it by at most $-2M+2Lh\le-2$ using pre-lowering
mass. Thus no feasible request can fail forever. Offline insertion
costs at most $L(L-1)$ potential and deletion adds at most $L(L-3)$.
There are at most as many deletions as insertions. Each final live
token contributes at least two. For $T$ repairs, $F$ lowerings and
$Q$ final live tokens,

$$
  T+F+Q\le A=m(m+2)D_h,\qquad bF\le2T .
$$

During an upward scan the forward cutoff never falls. At most
one forward event enters per repair, zero on a lowering. Reverse
tokens accumulate. At a lowering the old threshold still fits.
The new largest fitting threshold either equals it, adding no
reverse tokens, or rises by at least one, retaining all old reverse
tokens despite the height decrease. Therefore at most $K$ reverse
purchases occur in a completed scan and at most $Q$ in the last
unfinished one. Reverse the roles on downward scans. It follows that
$W\le T-F+KF+Q\le A+(K-2)F$. Since $(b+2)F\le 2A$, the stated
bound follows. At most $B+2$ positive heights exist even during a
repair.

Against a fixed feasible service vector for one request, the initial
potential is at most $(m+1)B+hL(L-1)=2hL(L-1)$. A test still failing
after $hL(L-1)$ repairs would allow another drop of two below zero.
At that point the controller may refuse and discard its speculative
output. This proves infeasibility at $h$ even if $K$ slots would have
sufficed.

For $K=\lceil(1+\epsilon)h\rceil$ and $0<\epsilon\le1$, this gives
$O(\epsilon^{-2})D_h$ events and $O(h/\epsilon)$ words. The direct
integer controller avoids the additional logarithm in the fractional
comparison in §7. Its updates can still cost more CPU than replay.
For the [classical paging lower bound](https://doi.org/10.1145/2786.2793),
take $K+1$ disjoint directed arcs and repeatedly ask about an arc for
which neither first event is resident. A deterministic online
controller pays at least once per request. Offline, initialize
at cost $h$ with the first forward event for the requested arc and a
uniform subset of $h-1$ others. A miss replaces the event of the last
request with the event of the new request.
For distinct consecutive arcs the old arc stays precisely when the new
one was resident, with probability $(h-1)/K$. The other arcs remain
exchangeable, preserving uniformity. The miss probability after
initialization is at most $(K-h+1)/K$.
Some offline path costs no more than the expectation. On long streams
this gives a lower bound of $K/(K-h+1)$ and leaves a linear factor
in $1/\epsilon$ open. The bound depends on requiring live proof for
every occurrence.

**Proposition 5 (cost of this sweep).** Proposition 4 is tight in its
dependence on $\epsilon$ for this controller. Take even $n\ge4$,
$h=2n$ and $K=m=2n+1$. All requested lists are empty. Either list
end proves a negative. A triangular sequence of requests sets up
exactly one token of each height $0,\ldots,m-1$ in each role. Every
threshold now selects $m-1$ tokens. Request a pair sitting one below
the two cutoffs. Both increments would make the load $m+1$, forcing
the scan onward. Successive thresholds force a lowering and
reversal after $m$ repairs. A carefully chosen root can advance again
at the next threshold. This rotates the assignment of heights to
roots without changing their distribution after a pass.

The [fixed rotations](sweep.md) force $n^2$ passes at $m-1$ purchases
each while the same $2n$ offline tokens cover every request after
setup. Requests with fresh endpoints extend a matching to the
offline schedule's cost $m+n$. Thus $W/D_h\ge n^2(m-1)/(m+n)$ with
$\epsilon=1/(2n)$. This obstruction exploits the sweep's update order.
The gap for other deterministic policies remains open.

Can the machine avoid this cost by delaying loads and consulting
discarded suffixes until eviction? For a physical adapter with
forward-first ties and FIFO eviction of surplus events, a
[second fixed stream](bypass.md) again forces quadratic dependence
on inverse slack. It interleaves copies of the rotations so that
needed surplus events have already left the queue. Extra requests
force the missing reverse purchases. For $K=19{,}598$ and
$h=19{,}319$, replay of 3,878,083 requests costs 3,858,617 physical
purchases against an exact 29,184. Changing the eviction order
invalidates this construction.

### 5.6 Independent oracle

Each monotone decision predicate has finitely many maximal false
cells. The cell $(i,j)$ excludes all allocations with
$x_s\le i$ and $y_t\le j$. Thus a feasible vector must satisfy
$x_s\ge i+1$ or $y_t\ge j+1$ for every such cell. Conversely every
false cell lies below a maximal one. It suffices to keep only named
thresholds on each root and charge successive differences.

Create a directed cut network with forward purchases on the sink side,
reverse purchases on the source side. Put each forward charge on an arc
from the network source and each reverse charge on an arc to the sink.
Force prefix closure by arcs from lower to higher forward thresholds and
higher to lower reverse thresholds. Each disjunction forces an arc from
its forward threshold to its reverse threshold. A forced arc receives
capacity one greater than all finite charges combined. Assigning all
thresholds is cheaper than cutting such an arc. Thus finite optimal cuts
encode feasible prefixes and each feasible rounded vector induces a cut
with the same cost. This is an instance of
[graph closure](https://pubsonline.informs.org/doi/10.1287/mnsc.22.11.1268).

An independent [reader and replay](../crj-prefix-inspection.md)
can inspect selected prefixes rather than exhaust every search.
For a replayed trace of cost $W$ with inspected length $p_v$ on
coordinate $v$, an unknown direct threshold is at least $p_v+1$.
Place it there for an optimistic cut and at $W+1$ for an observed
cut. Include observed joint witnesses in both. Any unobserved meeting
extends at least one inspected prefix. The optimistic axis covers
that extension, while the measured allocation already proves all
demands for the observed cut at cost $W$. A minimum observed cut can
therefore use only real evidence. The two costs enclose the optimum.
Refine unseen lengths purchased by the optimistic cut. Equality proves
the exact optimum. A budget stop with unequal costs yields an interval.
These checks occur outside timing. The reader reuses the stored relation.
Independent answers check the graph and result separately.

## 6. Evaluation

We distinguish changes to storage, intermediate bindings and search
from their effect on complete answers. A control-to-treatment time
ratio above one favors the treatment.

### 6.1 Inputs, clocks and validation

The primary real graph is the [HDT release](https://doi.org/10.5281/zenodo.13741626)
corresponding to [WDBench](https://iswc2022.semanticweb.org/wp-content/uploads/2022/11/978-3-031-19433-7_41.pdf).
The [source audit](../perf-vldb-wave49.md) found 3,602,161 duplicate
occurrences among 1,257,169,959 source rows. The original HDT has
1,253,567,798 distinct triples. The measured variant `derived-55-v1`
[maps](../../bench/vldb/wdbench/variant.json) 54 object IRIs rejected
by the parser and one language tag, affecting 56 triples. Same-graph
verification applies that mapping to the independent reader. The original
HDT is a separate sensitivity check. The
[frozen query wrapper](../../bench/vldb/wdbench/README.md) requests
all bindings, without an added limit, for 280 single BGP, 681 multiple
BGP, 498 optional, 660 path and 539 conjunctive path cases.

Full coverage used a GCP high-memory N2 with four vCPUs and four
Rayon threads, 6 GiB index cache, 1 GiB query budget, 12 GiB cgroup,
no swap or statistics, 60 s deadline and 2 s supervisor grace.
Caps were 100,000 rows and 32 MiB. Refusals, deaths, capped and
unsupported results stay in the denominator. HTTP drains loopback
responses. ID timers stop before typed export. Owned Rust materializes
terms. Restarts change cache history. Treat independent process starts
as replicates and single sweeps as censuses.

We check names, term kinds, lexical forms, datatypes, languages,
unbound slots and multiplicities, respecting order up to ties.
Full sweeps separate unsupported blank nodes. Agreement across APIs
of one executor cannot verify correctness independently.

For §2 a [training suite](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/bench/vldb/system/oxigraph.md) crosses
seven graph families with four sizes and nine queries. PyOxigraph
0.5.13 matched all 252 typed bags from the generator, including 22
empty results. This is an untimed check of the reference data.

### 6.2 Space versus access

The [billion-triple import](../perf-vldb-wave48.md) at `093305c9`
took 2,169.78 s, or 577,740 triples/s, with 2,065.23 CPU seconds and
7.154 GiB peak RSS. The four orders, dictionary and manifest occupy
21.101 bytes per triple. This one import reads an already coded input
and lacks a sampled scratch peak. A separate [local pilot](../adaptive-frames-v1/README.md)
sampled 1,024 full frames per order and reduced estimated WDBench
index-only bytes per triple from 18.714 to 15.107 with adaptive lanes.
That sample excludes the dictionary and any partial final block.
The new lanes also increased measured decoding work on that host.

How much room would one payload leave? Retaining only the existing
SPO, dictionary and manifest costs 10,802,506,248 bytes, or 8.617
bytes per triple. A 12-byte target leaves 4,240,307,328 bytes for all
other structures. An 8-byte target would already be short 773,963,864
bytes. These [budgets](experiments.md) apply only to those unchanged
files. A different canonical representation can change all three.

The [17-layout experiment](../shared-layout-study.md) used three
synthetic fixtures with 4.29, 9.21 and 9.72 million triples. The 102
builds are two mirrored passes over each fixture and layout. The
stopped first attempt retains twelve other builds separately. The
completed study verified all 2,856 query responses against independent
generator equations. Before each of 476 launches, `mincore` reported
no resident pages for the six store files. Startup may have loaded
pages before the first request. Each process supplied one first request
and five repeats. Device caches were uncontrolled.

**Table 1. Sharing at fixed adaptive encoding.** For `a3355c41`,
local, shared and filtered denote local POS, consecutive references
and predicate-filtered references. Throughput is in millions of triples/s.
HTTP columns sum per-query medians in ms. Temporary space is the
sampled peak divided by final store size.

| Synthetic fixture | POS | B/triple | M/s | Temp/store | First | Repeat |
|---|---|---:|---:|---:|---:|---:|
| WatDiv-like | Local | 9.581 | 1.545 | 5.40 | 187.4 | 127.9 |
| WatDiv-like | Shared | 8.157 | 1.526 | 6.35 | 191.9 | 129.9 |
| WatDiv-like | Filtered | 8.157 | 1.524 | 6.35 | 187.8 | 133.5 |
| BSBM-like | Local | 10.482 | 1.587 | 5.72 | 335.4 | 180.0 |
| BSBM-like | Shared | 9.616 | 1.561 | 4.99 | 360.0 | 182.3 |
| BSBM-like | Filtered | 9.380 | 1.570 | 5.12 | 369.0 | 181.4 |
| LUBM-like | Local | 9.953 | 1.250 | 6.03 | 890.8 | 621.3 |
| LUBM-like | Shared | 9.669 | 1.224 | 5.89 | 870.8 | 613.1 |
| LUBM-like | Filtered | 9.305 | 1.231 | 6.12 | 901.2 | 626.5 |

On the BSBM-like graph, consecutive borrowing saved 7,969,786 bytes
yet cold HTTP worker reads over both passes rose from 70.15 to
84.29 MiB. Filtering saved another 2,169,414 bytes and raised reads
to 89.14 MiB. The read counters include startup and read-ahead.
They cannot identify the donor's contribution alone. On the LUBM-like
graph, sharing lowered the first HTTP total while increasing the
corresponding ID total from 370.1 to 397.8 ms. No layout dominated
the frozen `198e5420` control in both orders on size, build rate and
all four latency totals across the three fixtures.

At `633d9747`, reducing the donor allowance from 1,000 to 500 calls
per thousand POS frames increased all three store sizes. On the
LUBM-like fixture, calls fell from 37,969 to 18,984. The store grew
by 629,683 bytes and an uncached pass would request 91,569 additional
bytes. Both first-request HTTP totals still improved. Across the
[six-arm comparison](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/pos-call-study.md), 36 builds passed
verification and all 1,008 responses matched the generator. In a
separate [offline replay](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/pos-regret.md), eight extra misses
could strike up to 32 or 128 of 1,024 sampled frames. Across six
panels and six budgets per panel, the priced design reduced modeled
full-pass bytes by 1.00–10.01% and increased stored POS payloads
by 3.42–41.10% compared with optimizing for one miss per frame.

Can the builder avoid encoding alternatives it discards? At
`815b3486`, [computing exact lengths](https://github.com/odysa/triplelight/blob/9e5647aee386466bc6247fbe7cf02ddaac60a4e3/docs/pos-profile-study.md)
won all 24 paired builds across both caps. Median throughput rose
1.2–1.7% but remained 3.8–5.5% below V5 at `ba0afc6d`. All 60 builds
passed verification and 840 query responses matched. The algorithms
produced identical files at each cap. Even with identical readers,
two LUBM-like queries on one cold HTTP pass moved by +31.46 and
−20.95 ms. These differences measure variation in the control.

A [codec ablation](https://github.com/odysa/triplelight/blob/30d35014708f367a066fbeed1bfe5ff7d19f16fa/docs/paired-lane-savings.md)
separated gaps and dictionaries over 84 builds and 1,176 validated
responses. On WatDiv-like data only 102 dictionary bytes survived
competition with gaps. On LUBM-like data the two saved 24,133,732
and 22,230,925 bytes separately, 46,283,731 together. Sharing saved
another 2,753,336 bytes but raised both first-request totals.

For §3.3 we [tested small shift tables](directory-shifts.md)
on blocks of 64 singletons. With three source IDs and 32 fast
one-bit queries, a constant shift and prefix corrections use
17 directory bits, below the 19 required for promised positions.
The total was 113 bits against 109 when the directory names a
missing source for each pair of promised columns. On one uniform
input a 64-center table saved 247 bytes before bit packing and lost
372 after packing. With two further controls chosen after inspecting
results, no tested table won on any of 15 generated inputs.
All 29,097,984 reverse queries were exact. The test excludes forward
access and timing.

On [SP²Bench](https://arxiv.org/abs/0806.4627)
an [independent panel](https://github.com/odysa/triplelight/blob/e0e2d4098b5511db57ba9f94057676599452c35b/bench/results/system-sp2-v1/README.md)
compared `3264a034` with `55fd50c1`. At 1,000,206 triples the
store shrank from 20.472 to 17.230 bytes per triple. Of 3,242,638
saved bytes, 2,687,520 came from adaptive coding, 482,487 from term
packing and 72,631 from the interaction of adaptation and sharing.
Sharing alone saved zero. On a shared M1 Max the median of two
builds took 6.4% longer. Across all three scales, 944 of 1,224
primary attempts verified. The rest hit memory, time or embedded
Boolean-result limits. Separate expression tests exposed discrepancies
in both releases. This workload has no variable-length paths.

### 6.3 Do packed sources and reused joins reinforce each other?

The [joint experiment](../packed-joint-gcp.md) on 700,997 generated
triples crossed storage layouts with alternative join strategies.
Control `2f8e0620` and candidate `a3355c41` ran on one N2 boot with
statistics enabled. Each arm had two process starts in mirrored order,
two warmups and seven measured calls per query per start. Layouts ran
sequentially with uncontrolled page residency. The
[archive](../../bench/results/vldb-packed-campaigns/) across both
prototype studies covers 402 completed arm attempts and 38,010 timed
calls. A generator checked typed bags. A separate decoder checked
14,019,940 rows over four orders against V5.

**Table 2. Joint study on 19 queries.** Each time in ms sums the
per-query medians of two pass medians. The control reads V5. The last
four rows use the same full join policy. Each interface contributes
266 timed calls per row. Bytes include dictionary and metadata.

| Treatment | B/triple | HTTP | Owned Rust | Rust IDs |
|---|---:|---:|---:|---:|
| Control | 8.390 | 48.293 | 35.471 | 30.259 |
| V5, joins off | 8.390 | 47.563 | 34.679 | 29.565 |
| V5, full | 8.390 | 19.196 | 9.788 | 5.608 |
| Shared, full | 8.088 | 20.235 | 9.755 | 5.679 |
| Gap, full | 5.805 | 19.669 | 9.594 | 5.685 |
| Combined, full | 3.795 | 19.976 | 9.711 | 5.776 |

The combined layout saved 54.8% over V5. Sharing alone saved 3.6%.
The combined policy also admitted more codecs. At fixed V5, turning
off the new joins, then using decoded lists, streaming, reuse and the
full policy yielded HTTP sums of 47.56, 36.93, 26.16, 19.33 and
19.20 ms. The combined arm won over control on all 19 HTTP medians
and 18 in each embedded interface. On `15-tiny` its ratios were
0.792 for IDs and 0.989 for owned results. Against V5 with the full
join it lost in aggregate for HTTP and IDs.

On the six source-sensitive cases with combined storage, enabling all
packed sources reduced the streaming HTTP sum from 9.85 to 5.95 ms
and the ID sum from 7.03 to 2.94 ms. With reuse enabled it increased
those sums from 2.79 to 2.82 ms and from 0.212 to 0.303 ms. Repeated
work that a direct reader would avoid had already disappeared.
Extrapolating the separate gains would predict the wrong sign.

A [follow-up](https://github.com/odysa/triplelight/blob/4939def5997bf3db930beb86cb5df1ffe1f3b568/docs/packed-followups.md)
on 1,402,467 generated triples exposed the importance of prior
demand. Adaptive multi-input filtering cut the sum of eleven ID
medians from 8.290 to 6.531 ms while losing seven paired comparisons.
After seven other queries could populate the postings, the analogous
sums were 9.796 and 1.036 ms with no losses. Those seven queries cost
13.048 and 0.358 ms in the respective warm runs. Reuse changes the
workload and requires pricing its history.

Two additional studies separate intermediate work from search work.
In a [cyclic join](../perf-vldb-wave80.md), reusing the independent
suffix of a triangle and a leaf reduced four-thread ID time from
174.700 to 3.204 ms for the same 16,384 bindings under 8 MiB. Across
27 synthetic queries, 2,184 of 2,296 attempts including warmups
matched the typed generator and 112 returned the expected memory
refusal. In a [mask experiment](../crj-endpoint-domains.md),
18 active large cases required 2,172 endpoint tests instead of
655,360. Both arms spent 1,300 traversal events. Across the study
8,268 results matched the independent evaluator and 72 attempts
exhausted the budget.

A [fan experiment](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/crj-fan-gcp.md) at `0aa977a4` stored the
Boolean results of small ordered products. On 14 targeted cases,
exact reuse skipped 732,332 of 1,142,592 checks. Allowing a subset
to reuse a larger mask saved 100 more. All policies still delivered
67,876 events. None of 54 held-out inputs hit a mask. The complete
study verified 24,560 answers across ten policies.

We can also hold the search fixed and change its physical access.
At `f036c2c3` the [frame study](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/crj-frames-gcp.md) used one V5
store with 177,152 triples. At 32 MiB seven arms produced matching
demand, event and proof digests on 36 cases. Reusing resident positions
replaced 366,495 of 577,608 general seeks. Combined with direct arrival
and range checks, decoded reuse yielded paired geometric mean ratios
of 1.127 for IDs and 1.068 for HTTP relative to the frame control.
Forcing packed access where eligible yielded 0.691 and 0.764. Even
restricting it to confirmed continuations gave only 1.003 and 0.995.
Each ratio uses two mirrored rotations with 432 timed requests per arm
and interface. Decoded reuse raised the pooled HTTP p99 from 7.009 to
7.273 ms. The sign reversed when one of four launch positions was
omitted. Across both budgets, including diagnostics and warmups,
12,872 requests matched the generator and 88 hit the 1 MiB limit.

### 6.4 How much can a group certificate pay?

In a [factor experiment](../crj-scheduling.md) we varied the number of
exterior labels and the initial matching on common-hub and private-decoy
products of widths 128, 512, 2,048 and 4,096. The study pinned `7c91e257`
and `e9b42206`, using a single N2 boot. At 256 MiB, three mirrored
blocks with one warmup and five timed calls per start assigned 288
requests per policy and interface. Each two-label arm completed 288.
Each one-label arm completed 216 with 36 timeouts and 36 memory
refusals. The two large decoys have no common timing ratio.

**Table 3. Six common completions of eight inputs.** Entries are
per-block geometric means of paired median ratios. Each query median
uses ten timed calls in that block. A larger ratio favors the named
change.

| Change | Embedded ID ratios | HTTP ratios |
|---|---|---|
| Add second label, ordinary pivots | 3.58, 3.81, 3.73 | 2.75, 2.75, 2.78 |
| Add second label, matched pivots | 4.87, 4.86, 4.46 | 2.95, 3.08, 3.10 |
| Add matching, one label | 1.53, 1.60, 1.69 | 1.47, 1.48, 1.48 |
| Add matching, two labels | 2.08, 2.04, 2.03 | 1.58, 1.65, 1.65 |

With ordinary pivots the second label yielded HTTP ratios of
0.65–0.70 on the 128 common hub and 67.43–70.81 on the 512 decoy.
On a separate 128 MiB scale panel with seven families, the control
completed 6 of 42 assignments per interface. Paired search completed
16, retirement 24, either one-label policy 34 and either two-label
policy 38. Both two-label policies ran out of memory on the two
largest split graphs. Only three queries completed under every policy.
The full study including diagnostics and warmups preserves 9,830
verified answers, 484 memory refusals and 202 timeouts in 10,516 attempts.

On 54 held-out inputs
including six ineligible controls, the [posting study](../crj-posting-experiment.md)
compared eager meeting to the cache-aware schedule of §5.4.
Seeks fell from 149,682 to 11,022. Deliveries barely moved, from
149,682 to 149,679. The geometric mean ratios were 0.981 in Rust and
0.995 over HTTP. All 19,104 attempts across the tiny, training,
held-out and separate targeted suites matched independent typed answers.
The scheduler still paid for delivery and directory maintenance.

A [helper experiment](https://github.com/odysa/triplelight/blob/ef1bd121da583c842f5b76f4558b07c363c1c4bf/docs/crj-frontier-helpers.md)
checked pending exits against earlier proofs and sometimes advanced
a search from a pending vertex. The combined policy reduced events
from 355,506 to 9,672 on twelve targeted residual cases. A hindsight
choice between the separate techniques used 8,418. On 54 held-out
cases the combined count instead rose from 149,682 to 153,345.
The two embedded timing blocks gave opposite signs. All 36,366
requests including diagnostics and warmups matched the generated
answers. Arbitrary helper roots expand the proof family beyond §5.1.

### 6.5 Can the work comparator be trusted?

Does minimizing roots suffice? In a loopless directed clique on $n$
vertices, demand $(s,s)$ then $(s,z)$ for each vertex under positive
closure, where $z$ has only an isolated loop. Omitting any forward
root requires its reverse counterpart and $z$, so the unique minimum
cover uses all forward roots. Each must exhaust, costing $n^3$ in
total. Paired meeting takes $2n+4$ with identical neighbor order.
The diagonal searches meet on their first edges and two rounds
exhaust $z$ once. At $n=256$ both [engine interfaces](https://github.com/odysa/triplelight/blob/503eb525fe9353748fd944963ac4947a74a6c5a1/docs/crj-native-cover.md)
confirmed 16,777,216 versus 516 events. Across 48 eligible synthetic
replays at 32 MiB the cover beat meeting 24 times but paid
17,191,371 versus 149,682 events per interface. Running a matching
first paid 151,152. All 3,840 attempts across splits, budgets and
policies returned the generated bag.

A [sparse product oracle](https://github.com/odysa/triplelight/blob/4764b3e2d78d277f9cbc7d94305312da65908223/docs/crj-rectangle-proof.md#exact-offline-cuts-for-products-with-exceptions)
agreed with the Cartesian cut and independent branching on 17,360
cases. On a $32{,}768$-by-$32{,}768$ synthetic product with one
exception it used 196,609 directed arcs. The exact optimum was
131,069 events, compared with 196,604 online. The product counts
potential demand pairs, independently of stored triple count.

An [exhaustive check](../../bench/results/crj-theory/exhaustive.json)
enumerated 160,000 monotone instances on two sources and two targets
with 256 length vectors per instance. Over 3,530,026 memoized states
covering all unresolved pivot orders, the maximum positive-cost ratio
was two. The cut and brute-force optima agreed. The
[graph checks](../crj-theory.md) also exhaust all 512 directed graphs
on three nodes including loops, testing both directions and both
zero-or-more and one-or-more semantics.

The [eviction study](../crj-eviction.md) compared a full state dynamic
program with enumeration of witness calendars. All 16,176 checks
agreed across 1,296 small monotone cases, 4,096 graph streams and
capacities one, two and four. At four slots, `near` chose the cheaper
matching extreme at each rank increase after the first. It completed
exactly the 3,866 streams
with finite $D_4$.
It delivered 83,006 events on those streams against a summed optimum
of 30,978 and abandoned 5,836 events elsewhere. The largest individual
ratio was $57/11$. The paired reset policy completed 2,632 streams,
including all 2,076 with finite $D_2$. Its 45,192 successful and
12,776 abandoned events describe a different population.
These checks price logical events only.

The separate integer sweep check (`docs/crj-heights.md`) covers
six capacity pairs across the same 5,392 instances. Of the 32,352
assignments, 22,846 had finite offline cost at the comparison capacity.
On 3,866 graph streams with finite $D_4$ the five-slot sweep bought 76,378 events
against 30,978 offline and 81,550 for `near` with five slots. The
worst per-stream ratio was 4.3 against the bound of 61.25. Across
all 4,096 graph streams at these capacities, 76 refusals discarded
12,002 purchases. At four slots against $D_2$ the aggregate comparison
reversed. On 2,076 feasible graph streams the sweep used 32,940
events against 29,030 for `near`. These finite checks do not estimate
how often a production workload would favor each policy.

For Proposition 5 with 65 online slots and 64 offline, the sweep
bought 67,824 events on 68,769 requests. The exact offline cost
was 97. The [checker](sweep.py) verifies all purchases, service
decisions and matching endpoints on eight instances, including
replicated streams with up to 727 slots.

### 6.6 What reaches the operator on WDBench?

An [instrumented sweep](../crj-corpus.md) at `25b1457a` observed ten
bound-pair batches in 2,658 queries. Nine completed within the standard
limits. Their share of successful control time was 13.90% for IDs and
13.12% for HTTP. The observed fraction depends on the producer and
query budget. An eligible syntactic pattern can run out of memory before
dispatch. Capturing the ten cases before comparing policies protects
this diagnostic comparison against selecting only the later wins.

**Table 4. Full [coverage census](../crj-corpus-meeting.md).**
Each row accounts for 2,658 requests. The control `8627e703` and
meeting `83c9f768` shared a boot. Other outcomes denote memory
refusals, byte and row caps, unsupported blank-node comparisons and
timeouts. No cgroup reported an OOM kill.

| API and arm | Typed | Memory | Byte | Row | Blank | Timeout |
|---|---:|---:|---:|---:|---:|---:|
| IDs control | 1,211 | 751 | 1 | 645 | 44 | 6 |
| IDs meeting | 1,211 | 752 | 1 | 646 | 44 | 4 |
| HTTP control | 1,211 | 752 | 531 | 116 | 44 | 4 |
| HTTP meeting | 1,211 | 752 | 532 | 116 | 44 | 3 |

**Table 5. Times for Table 4.** Nearest-rank quantiles in ms cover
only the identical set of completed typed bags. Throughput divides
typed completions by the full serial job in seconds including launches,
checks and cleanup.

| API and arm | p50 | p95 | p99 | Typed/s |
|---|---:|---:|---:|---:|
| IDs control | 2.235 | 669.096 | 5,117.980 | 0.433 |
| IDs meeting | 1.543 | 606.985 | 3,259.173 | 0.494 |
| HTTP control | 13.356 | 774.453 | 3,728.806 | 0.218 |
| HTTP meeting | 13.688 | 760.201 | 3,012.949 | 0.223 |

The four runs agreed on 8,880,047 rows including 110 empty answers.
We [rescored](rescore.py)
the archived bags against [Jena](../perf-vldb-wave75.md) and HDT
on the same graph. Their earlier references covered 1,073 distinct
queries. Direct HDT evaluation matched all remaining 138 completed
queries (656,254 rows). This verifies every completed bag in Table 4.
The 1,447 incomplete queries per run and later binaries remain outside
this comparison.

Among 1,211 matched cases, 541 ID and 728 HTTP clocks increased.
Geometric means of the paired ratios were 1.229 and 1.004.
The ID jobs each used a single worker and reached the 12 GiB
cgroup limit. HTTP required 532 and 533 starts. Process order, page
history and the timing of failures differed between jobs. In
`c2rpqs/143` the timeout became a cap on 709,993 rows. That change
accelerates the job without adding a completed answer. One sweep per
arm cannot attribute the observed quantile shifts to CRJ. Full sweeps
for forward, reverse, degree, independent and shared paired policies
remain pending in this archive.

### 6.7 What accounts for traversal and query time?

**Table 6. Instrumented work on ten observed batches.** The
[diagnostic runs](../crj-corpus-cohorts.md) used `83c9f768` with
six policies, one seek per delivered event and no capacity fallback.
The scheduler clock in ms subtracts timed probes from the search
interval on the ID interface. The degree heuristic made 41,740 extra
degree requests. The column for nine excludes `c2rpqs/143`.

| Search | Events, ten | Edges, ten | Events, nine | Scheduler |
|---|---:|---:|---:|---:|
| Forward | 685,798 | 388,321 | 19,408 | 196.24 |
| Reverse | 16,727,432 | 8,757,473 | 10,715,124 | 2,924.88 |
| Degree | 607,655 | 340,681 | 25,593 | 183.80 |
| Independent paired | 16,763,884 | 10,849,924 | 289,444 | 1,113.46 |
| Shared paired | 668,034 | 414,635 | 19,780 | 231.65 |
| Shared meeting | 666,578 | 413,589 | 19,420 | 276.46 |

On `/234`, reverse spent 10,692,218 events, forward 179 and each
shared policy 358. Conversely meeting saved only 1,456 events over
paired on the ten while increasing the instrumented scheduler time.
The [trace experiment](../crj-prefix-inspection.md) recorded 27,227,058
candidate rows with 416,443 distinct demands summed over the ten.
It raised output limits to one million rows and 512 MiB. Each policy's
732,075 output rows then matched independent HDT evaluations. Two
traces exceeded recorder capacity. Larger tracing allowances on rerun
reproduced the original counters, yielding twenty certified traces
in 22 attempts. The separate checker spent 253,899 extra inspections
for direct certificates and 248,274 for meeting. The ratios of total
events to total optima were $668034/410929=1.626$ and
$666578/409593=1.627$. Better certificates lowered both costs.

With limited memory the comparison changes. A [bounded replay](https://github.com/odysa/triplelight/blob/93ab2c3723461d983d038df1afbac9251e57894c/docs/crj-eviction.md)
of the same ten demand batches restarted empty for each batch.
For meetings with $K=512$ slots the integer sweep charged 39,053,187
eager purchases. Deferring loads and retaining discarded suffixes
reduced this to 13,188,127. Consulting those suffixes before repair
gave 13,029,386 but increased purchases on four batches. For $h=448$
the summed dynamic optimum lies between 5,416,083 and 5,591,259.
The last policy therefore spent 2.33 to 2.41 times that optimum,
excluding scheduler work. At $(128,96)$ only eight of nine attempted
batches completed.

With diagnostics disabled, [two mirrored blocks](../crj-corpus-mirror-results.md)
provided four process starts per policy and interface, with no warmup.
Each interface returned 288 independently matched bags from 320
requests. All 64 failures occurred on `/143`. Over 36 successful
observations per arm, control, forward and meeting totaled 183.703,
30.442 and 30.778 seconds for IDs and 184.344, 32.884 and 32.942
seconds for HTTP. Four queries accounted for 98.5% of the ID
savings and 99.1% of the HTTP savings reported for the main comparison.
On these completions the simpler forward policy already captured
most of the savings and had the lowest total of the three.

Can the producer reduce work even on `/143`? The two arms of its
fan enumerate pairs from each center's ordered neighbor list.
[Sharing list prefixes](https://github.com/odysa/triplelight/blob/44e509f319fba01cfd56dd35ea0681dfe647f6f9/docs/crj-fan-prefix-proof.md)
reduced 15,207,731 positions to 2,815,825 path calls. All 413,014
distinct pairs kept their order of first occurrence. Meeting still
used 647,158 events. Local checks of `6201600b` completed 21 of
32 attempts with eleven memory refusals. These work counts exclude
timing and leave 709,993 answer rows to return.

A [producer intervention](../crj-corpus-extensions-results.md) at
`ec899a32` compared with `198e5420` changed the number of answers.
On fifteen selected queries, each of four passes per interface
completed thirteen instead of nine under the original answer caps.
With larger budgets both reproduced `/143`. Every policy still
exhausted memory on `/217`. The empty `/124` regressed by a paired
median of 138.096 ms over HTTP and 6.593 ms for IDs. Only the HTTP
arm had a worker replacement just before that query. Across eight
schedules, 850 assignments yielded 486 independent typed matches,
332 memory refusals, sixteen timeouts, eight row caps and eight byte
caps. A separate interruption preserved 195 observed outcomes with
45 unknown. Selection used earlier coverage evidence. These four
additional completions motivate changing the producer, but they give
no estimate of new completions in an unexamined corpus.

A [later study](https://github.com/odysa/triplelight/blob/9e5647aee386466bc6247fbe7cf02ddaac60a4e3/docs/crj-corpus-v3-results.md)
revisited `/217` at `8b631bad`. It allowed one million rows, 512 MiB
of output and 180 seconds. With the query budget still 1 GiB,
the earlier plan exhausted memory on all four timed attempts per
interface. Processing the joins between two closures one seed at a
time returned all 183 rows on every attempt. Batching 64 seeds
visited the same 54,833 edges. The two HTTP block ratios for batching
were 1.094 and 0.988.

On three other selected queries, sharing meeting searches gave block
ratios of 10.24–10.93 over disabled execution across both interfaces.
Masking repeated endpoints then reduced decision-table probes from
8,963,348 to 1,509 at a fixed 10,234 events. Against the corresponding
scalar producer the ratios were 1.06–1.09. Across eleven selected
queries, 468 diagnostic and 192 timed assignments produced 627
independent HDT matches, 30 memory refusals and three deadlines.

A [training study](https://github.com/odysa/triplelight/blob/f0200c22a29888e8962f972d724ef52e66ce9f47/bench/vldb/crj/bound_selection.md)
moved a unary path test to the key producer. A bounded preview
first established the original greedy order from unfiltered rows.
On four selected cases at 1 GiB, join-step outputs fell from
50,971,628 to 340,418 while inferred predicate tests rose 3.00%.
Compaction alone raised all four reservation peaks. Across 396
untimed attempts including controls and lower budgets, 176 verified,
218 hit memory limits and two timed out.

### 6.8 External controls

At `b1ee041a` an [earlier study](../perf-vldb-wave50.md) ran
54 generated requests on one N2 boot. Each arm had a 24 GiB
cgroup without swap. Six paired starts alternated order, with
one warm and one timed pass. Containerized QLever cleared its
result cache per request. Other engines ran natively. HTTP drained
SELECT JSON and the owned interface built RDF terms.

**Table 7. Historical warm controls.** Median over six blocks of
within-block geometric mean peer time divided by TripleLight time.
BSBM pc28500 and WatDiv SF100 had twenty distinct requests each.
LUBM 100 had fourteen labels and twelve distinct texts.

| Peer and interface | BSBM | LUBM | WatDiv |
|---|---:|---:|---:|
| Oxigraph 0.5.14 HTTP | 2.983 | 11.224 | 12.855 |
| Fuseki 6.4.0 HTTP | 14.186 | 18.783 | 13.942 |
| QLever `173d20c` HTTP | Withheld | 12.030 | 21.024 |
| Oxigraph 0.5.14 owned | 5.088 | 25.534 | 34.657 |

Two BSBM QLever launches had startup and metadata failures. On the
completed attempt 13/20 texts differed from the strict Fuseki
reference in every block. In a [separate study](../perf-vldb-wave22.md)
with unequal limits and one start, Virtuoso 7.2.18-dev passed
14/14 LUBM, 20/20 WatDiv and 13/20 BSBM comparisons. Explicit
string typing affected BSBM. Both studies predate the combined
operator.

## 7. Related work

**Shared and succinct indexes.** [RDF-3X](https://www.vldb.org/pvldb/vol1/1453927.pdf)
uses compressed permutations and merge joins.
[Hexastore](https://www.vldb.org/pvldb/vol1/1453965.pdf) already shares
terminal lists. [HDT-FoQ](https://perso.liris.cnrs.fr/pchampin/enseignement/semweb/slides/_static/articles/martinez_2012.pdf)
adds reverse access to a compact triple store. Most directly,
[Perego, Pibiri and Venturini](https://pages.di.unipi.it/pibiri/papers/RDF20.pdf#page=7)
§3.2 compress POS via OSP subtrees. Each subject becomes its rank
among an object's children. Their lookup per match slowed `?PO`
roughly threefold in their experiments. [WebGraph](https://vigna.di.unimi.it/ftp/papers/WebGraphI.pdf#page=3)
copies blocks from earlier lists. [Pibiri](https://pages.di.unipi.it/pibiri/papers/Slicing.pdf#page=5)
§3.1 represents full and empty chunks implicitly. Here a descriptor
replaces a POS payload only for an exact ordered interval in one
or two OSP frames. A direct comparison with per-subject ranks is
missing. One bidirectional
[Ring](https://doi.org/10.1145/3644824) supplies all six orders for
Leapfrog Triejoin. The [RDFCSA](https://link.springer.com/article/10.1007/s11227-022-04890-w)
[multijoin extension](https://users.dcc.uchile.cl/~gnavarro/ps/infsys25.pdf)
uses two compressed suffix arrays. [CompactLTJ](https://link.springer.com/article/10.1007/s00778-025-00945-5)
can switch between partial tries. Comparisons require equivalent
ordered operations and accounting for every auxiliary structure.

[Binary relations](https://doi.org/10.1016/j.ic.2013.10.003),
[compressed predicate matrices](https://link.springer.com/article/10.1007/s10115-014-0770-y),
[interleaved ternary trees](https://arxiv.org/pdf/1707.02759)
and [shared tensor slices](https://link.springer.com/chapter/10.1007/978-3-031-19433-7_4)
offer alternatives to independent ordered files.
[Graph grammars](https://doi.org/10.1016/j.is.2018.03.002) even
support reachability directly. Our directory question is related
to [succinct cell probes](https://epubs.siam.org/doi/10.1137/1.9781611973068.69)
and [queries with a sketch](https://doi.org/10.4230/LIPIcs.CCC.2026.41).
Section 3.3 guarantees a minimum fraction of fast reverse lists
over independent columns while allowing slower answers elsewhere.
[Local compression](https://people.eecs.berkeley.edu/~courtade/pdfs/PananjadyCourtade_LocalDecodableTIT2018.pdf)
also studies adaptive bit probes, including for sparse words.
[CliffGuard](https://doi.org/10.1145/2723372.2749454) studies physical
design under workload uncertainty. The frame study uses a
[budget on deviations](https://doi.org/10.1007/s10107-003-0396-4)
to model repeated misses. It evaluates regret against an informed
writer under the same donor allowance. It has no timing guarantee.

**Execution and factors.** [BitMat](https://cse.iitk.ac.in/users/atrem/papers/www10_medha.pdf)
and [TripleBit](https://www.vldb.org/pvldb/vol6/p517-yuan.pdf)
exploit compact RDF representations in joins.
[EmptyHeaded](https://ppl.stanford.edu/papers/emptyheaded.pdf)
specializes intersections to the set representation.
[Factorized aggregation](https://www.vldb.org/pvldb/vol6/p1990-zavodny.pdf),
[Kùzu](https://www.vldb.org/cidrdb/papers/2023/p48-jin.pdf)
and [adaptive factorization](https://www.vldb.org/cidrdb/2025/adaptive-factorization-using-linear-chained-hash-tables.html)
motivate avoiding intermediate products. The relevant distinction here
is the cost of a constraint between the factors. Initially a single
path atom couples all pairs. A few partial graph traversals can license
an aggregate over an entire residual group.

**Paths and covering.** [Distributed set reachability](https://sairamgv.github.io/data/mod954-gurajada.pdf),
[shared RDF suffixes](https://archives.iw3c2.org/www2013/proceedings/p423.pdf)
and [two-hop labels](https://epubs.siam.org/doi/10.1137/S0097539702403098)
give direct precedents for answering many reachability questions
together. A persistent index can answer a question with less online work
than any cursor in §5. [Compressed RPQ evaluation](https://aidanhogan.com/docs/ring-rpqs.pdf)
and [acyclic conjunctive paths](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ICDT.2026.18)
address richer query languages. [Orionet](https://www.cs.ucr.edu/~xdong038/files/papers/2025/ppsp.pdf)
shares bidirectional shortest-path searches and selects roots by
bipartite cover. For Boolean requests, buying just the necessary
prefix of a root changes the objective. The direct comparator is a
bipartite [directed power vertex cover](https://dmtcs.episciences.org/articles/4256/download).
Proposition 1 uses known sparse monotone covering. Our algorithmic
question is how to discover and charge a still-unresolved pivot
without enumerating the weighted product.

Under eviction a failed test reveals two necessary alternatives, as
in [paging with request sets](https://cs.idc.ac.il/~tami/Papers/tocsReqSet.pdf#page=12).
Further alternatives emerge as prefixes extend. Comparisons with
[positive body chasing](https://arxiv.org/pdf/2304.01889) require care.
Fractional covering with slack can move mass among constraints. A
cursor state must be integral, prefix closed and resident when the
request is served. A [separate reduction](chasing.md) exposes all
predecessor clauses on a failed test, sorts the fractional values along
each chain and rounds them with opposite thresholds on the two sides.
For $h\le K<2h$ it yields
$O(\delta^{-2}\log(8/\delta))D_h$ purchases with
$\delta=(K+1-h)/h$. Thus one can already obtain a constant for fixed
positive augmentation by combining that fractional theorem with a
rounding argument. The [novelty matrix](novelty.md) records further
precedents, comparison requirements and counterexamples.

## 8. Limitations and conclusion

Ordered IDs, binding multiplicity and Boolean reachability impose
different constraints on reuse. Packing helped less once queries
reused postings. A second witness helped an adversarial product
and cost time on a small hub. In the selected WDBench cohort the
largest change in completion preceded traversal.

A full-corpus comparison of weighted producers, adaptive shared
frames and CRJ together remains open. Hold codecs, dictionary
and budgets fixed, remove each optimization and record changes
in demand. Coverage lacks owned results, independent verification
of every completion, repeated cold trials and concurrent throughput.

The [bidirectional experiment](architecture.md) compares navigation,
selective replication and shared neighborhoods under six logical
orders. Each needs testing with intersections, weighted factors
and CRJ on an independent workload.

## Artifact guide

Run `python3 -B -m docs.vldb.evidence` to check the seven tables.
Replace `evidence` by `example.check` for the query, `navigation`
for reverse access, `chasing` for fractional bounds or `sweep` for
fixed streams. Recreating private traces needs the [mapped graph](../../bench/vldb/wdbench/README.md)
and pinned binaries.
