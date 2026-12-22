# TripleLight: Eliminating Redundancy in RDF Storage and Query Execution

## Abstract

Plans that save space can read more data or hold more search
state. TripleLight shares ordered lists across RDF indexes,
counts bindings by endpoint and passes these weights to a
competitive reachability join. We prove that grouping equal
neighborhoods by direction preserves a common witness at any
pair of search pauses. Immediate class credit can almost double the
number of paired rounds. Delaying a direct proof until its
selected ID is covered guarantees that grouping never increases
that count on the same ordered product.
On a controlled weighted count, sharing shrank four index files
by 66%. A cursor on the smaller store read the fewest bytes.
Materializing packed lists increased those reads by 88% even
though both plans served the repeat from cache. On a held-out
synthetic graph, the geometric mean speedup over nine warm HTTP
queries was 10.34. One intersection slowed slightly. On 100 million triples, one
index cut the 99th percentile from 72 to 53 ms, yet four
calls pushed the warm sum from 0.86 to 58.38 s. In fourteen timed WDBench sweeps
on 1.25 billion triples, the same 1,211 of 2,658 answers
matched independent typed references. Ten queries reached the
bound-pair operator in a diagnostic run. On the nine verified
ones the geometric mean HTTP ratio favored meeting search by
4.01. Across all verified queries the ratio was 1.004.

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

We study three connected choices.

1. **Ordered access.** We compare sharing sorted intervals across
   indexes with storing one relation of equal neighborhoods. In
   either case a seek must return the first qualifying original ID.
2. **Factorization.** Packed intersections and endpoint weights
   avoid constructing independent witness products. A change of
   role at a shared variable requires actual term identity.
3. **Competitive reachability joins.** We transfer certificates
   between term and class searches. This bounds the offline
   optimum. We then show how to preserve the work bound of
   the actual paired schedule as well.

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

In target order $t_1,t_2$ the rows of the contribution matrix are
$(6,2)$ and $(3,0)$. Thus `SELECT ?s ?t` would return eleven rows.
[Enumerating the bindings](example/check.py) gives `COUNT(*)` of
11, three without the witness patterns and four if we also drop
the second and third restrictions, letting $s_3$ participate.

### 2.1 Physical boundaries

SPO, OSP, PSO and POS denote lexicographic orders of subject,
predicate and object IDs within one dictionary and snapshot. POS
serves both the filters and reverse lookups. PSO serves forward
lookups. Subject and predicate also form a prefix of SPO.

**Figure 2. Three paths through the engine.** The middle plan runs
the query above from text to integer. The lower plan takes weights
as input and uses a different physical representation.

```mermaid
flowchart TB
    subgraph Before["Explicit plan"]
      A["Local frames"] --> B["Decode IDs"]
      B --> C["Binding rows"] --> D["Filter and aggregate"]
    end
    subgraph Native["Native SPARQL count"]
      F["Ordered frames"] --> G["Endpoint lists"]
      G --> H["Weighted factors"] --> I["CRJ count"]
      F -->|Ordered neighbors| I
    end
    subgraph Grouped["Class reader with supplied factors"]
      J["Class relation"] --> K["Ordered members"]
      K --> L["Class CRJ count"]
      M["Input weights"] --> L
    end
```

The [builder](../../crates/triplelight-storage/src/external_build/mod.rs)
and [reader](../../crates/triplelight-storage/src/disk_index/mod.rs)
interpret bytes. At `e2057861`, an opt-in
[count plan](../../crates/triplelight-exec/src/agg/count.rs)
starts with one empty mapping and one ungrouped,
non-distinct `COUNT(*)`. The
[recognizer](../../crates/triplelight-exec/src/path/source/factors.rs)
matches a basic graph pattern followed by a path between two
distinct variables. The [weight producer](../../crates/triplelight-exec/src/agg/count/weighted.rs)
counts each endpoint's independent extensions. For the example the
[path operator](../../crates/triplelight-exec/src/path/crj.rs)
tests a single-predicate positive closure on the resulting
[product](../../crates/triplelight-exec/src/path/crj/rectangle.rs).
When a shared witness couples the endpoints, the tested plan
falls back to explicit pairs. We measure this split in §6.3.
The class reader in §6.8 bypasses the SPARQL optimizer.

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

If other predicates interrupt a single-predicate frame, keep
the first and last ranks and filter its interval by predicate.
The same order argument proves exactness. A [layout study](../shared-layout-study.md)
prices $s$ descriptor bytes and $d$ donor bytes at $2s+d$
for one modeled miss, counting stored and read bytes. The
[capped writer](https://github.com/odysa/triplelight/blob/9cf487c1696f6a0de0d3deac29acab00b0ce30fd/docs/pos-call-study.md) also limits calls.
Merging two reads saves one call but reads the gap. Neither
model predicts device traffic under read-ahead or reuse.

### 3.2 Adaptive frame encoding

A column may use the existing packed deltas or offsets, gaps with
absolute restarts, or local dictionary ordinals where allowed.
For $n$ rows and width $w$, write $P(n,w)=\lceil nw/8\rceil$.
With $r$ restarts, the gap payload costs $1+9r+P(n,w)$ bytes.
A negative difference or one wider than the selected width starts a
new run. For $d$ local symbols the dictionary payload costs
$2+P(d,w)+P(n,\lceil\log_2 d\rceil)$. A large alphabet can make that
more expensive than plain packed offsets.

The [adaptive writer](../../bench/vldb/adaptive_frames.md)
samples candidates and prices the survivors exactly. Including
the old encoding bounds payload growth at fixed frame boundaries
and directory layout. A losing candidate can still use CPU.

### 3.3 How much can a reverse directory answer?

Assume a deterministic reader starts each lookup with all
degrees and the same directory state, including any warm cache.
At a fixed predicate, let each target independently choose one
of $C$ possible predecessor lists. Answering at least $t$ of
$m$ lists without a probe requires $C^t$ states. Each state
fixes $t$ answers and covers at most $C^{m-t}$ graphs.
Storing the same $t$ lists attains the bound.

With one bit per probe, cheap answers can depend on the graph.
Give twelve targets one predecessor each among three sources.
Two directory bits name the modal source. For each target
store an equality bit and one residual bit. At least four
queries finish on the first bit. A directory required to name
four cheap columns would need $(3/2)^4>4$ states since each of
those columns has at most two answers per state. Counting
query-dependent hits gives a [volume bound](directory-rate.md)
with a [greedy covering](https://arxiv.org/pdf/0910.3815#page=4)
upper bound. These estimates price directory states. An
[exact joint bound](directory-four.md) also charges payload.
Actual RDF lists can be correlated.

### 3.4 What survives when both endpoints are shared?

Three prototypes implement a common [ordered interface](https://github.com/odysa/triplelight/blob/41722375733cd0c1528ffb6fc520643b3a00ad0b/bench/vldb/unified/contract.rs).
One [transposes subject–predicate groups](https://github.com/odysa/triplelight/blob/9287b89f9f46516b38837c8d79a8c000eb352552/docs/unified-succinct.md)
before expanding their lengths into one object stream. A second
[assigns edges locally](https://github.com/odysa/triplelight/blob/df6f66778dbc052d84813582d8deeb521fdf742a/docs/unified-adaptive.md)
to forward or reverse access. A third [factors common stars](https://github.com/odysa/triplelight/blob/6928fbdac350fb2d3e1463b3f5fa1c407eff1048/docs/unified-radical.md)
and bridges incoming and outgoing roles on shared term IDs.

Our [class reader](https://github.com/odysa/triplelight/blob/25713c313c421dc709da0d4cd40041a4547f4b97/bench/vldb/unified/hybrid/README.md)
groups terms by their full sets of original $(p,o)$ pairs, giving
subject classes $S(x)$. Grouping by $(p,s)$ gives object classes
$O(x)$. Store one triple of class minima whenever the corresponding
rectangle is nonempty. Replacing either endpoint within its class
preserves the triple, so each rectangle is complete. The core and
maps reconstruct the relation exactly. After keeping just subject
minima, equality of object signatures still suffices. Every removed
subject has the same incidence at its representative. This also
justifies partitioning objects first during construction.

The core uses the first prototype's six logical orders. Each map
stores ascending nonminima, their distinct owners and a wavelet
matrix of owner codes. A joint map instead refines both partitions.
It can save one directory but lose shared triples. Each map with
$a$ aliases and $h$ owners pays for the two alphabets plus about
$a\lceil\log_2 h\rceil$ bits, before padding and navigation.

**Seeking an original term.** Translate fixed endpoints to minima.
For a free endpoint with lower bound $l$, let $h$ be the first
qualifying core coordinate at least $l$, or infinity. A better
answer in $[l,h)$ must be an alias whose owner precedes $l$.
Otherwise that owner is an earlier admissible core coordinate.
Check ascending aliases in the gap, or visit eligible earlier
owners and select their least member in the gap. The reader may
start with the former and finish with the latter. With two fixed
coordinates it heap-merges successive owners with unseen tails
of earlier classes. Emitting $k$ IDs with at most $b$ open
intervals takes $O(k\log(2+b))$ heap work plus navigation and
inverse selects. Broader scans may expand and sort a whole prefix.

**The cost of preserving IDs.** Fix $k$ anchors naming their
own subject and object classes. Use one predicate linking equal
class numbers. Place one extra ID in each of the $k^2$ class
intersections. Permuting these IDs preserves class sizes,
overlaps and positive reachability. But probing each ID against
anchors in both directions identifies its cell. Exact lookup
[distinguishes](role-classes.md) $(k^2)!$ graphs, requiring at
least 119,255 whole bytes somewhere in the store when $k=256$.

**Example.** Make one new copy each of $s_1,h,t_2$ in Figure 1,
expanding all combinations of incident triples once, including
their private properties. In this [39-triple variant](example/aliases.py),
the core holds 24 triples. The two endpoint lists with witnesses
yield 25 candidate bindings for nine pairs. The two source class
weights are 4 and 1, the two target weights 3 and 2. The original
reachability pattern on four class pairs now gives
$4(3+2)+1\cdot3=23$ answers. Copying only the internal witness
$h$ would add none.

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

A star multiplies independent degrees. A tree first sums each
child's weights over join keys. A [cycle](../perf-vldb-wave80.md)
can break independence. Two arms with $k$ possible middle
vertices each contribute $k^2$ ordered choices including the
diagonal only when no other constraint couples them. Projection
still emits every requested occurrence.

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

**Theorem 1 (interrupted class searches).** Use the classes of
§3.4, one common order of original IDs in both directions and
FIFO expansion. In a forward list keep the first ID of each
object class and the first ID of each live subject class. A class
is live if its members have any outgoing edge, including under
another predicate. Reverse swaps roles. Expand the seed even
when dead, suppress other dead expansions and charge one end
per expanded list. Treat queue membership and positive arrival
separately. Then every feasible allocation of raw prefixes gives
a feasible class allocation costing at most as many events, for
direct proofs or unrestricted meetings of actual IDs. At
corresponding interruption points the existence of a literal
meeting agrees in both directions.

**Proof.** Project the raw queue to subject classes. Keep the first
expansion of each live class. A later expansion sees a list already
completed. Within a kept list a deleted neighbor has made both
its direct arrival class and any live continuation available
earlier. Dead expansions have only an end. By induction on steps
the surviving tape is the class cursor. The number $\phi(i)$
of retained events by raw cut $i$ increases by at most one at
each step. It carries exhaustion to exhaustion and direct hits
to class hits. A return to the seed's class can supply a positive
arrival even when it enqueues nothing.

Let $x$ be the least common positive arrival in the two raw
prefixes. Edges $v\to x\to u$ make it live in both directions.
If *any* forward list had delivered $y<x$ with $S(y)=S(x)$,
then $y\to u$ and the reverse list into $u$ must already have
delivered $y$, contradicting minimality. The symmetric argument
uses $O$ in reverse. Both lists therefore keep $x$. If either
expansion was omitted, its earlier copy already delivered $x$.
Conversely each retained ID appeared in the raw prefix. This
also proves that each cursor can [store a minimum](role-reuse.md)
per live continuation class across all lists. Update minima
even after expansion, including positive returns through an alias.

For roots sharing a class take the maximum of their mapped
lengths, at most their sum. Every previously certified pair
remains certified and the class has exactly the same neighbors
for each member. This proves the claim. The [same construction](role-prefixes.md)
applies at every state of a stream. An increase in a class
maximum is bounded by the sum of positive raw increases, so
the offline cost cannot rise at a fixed live-event capacity.

The paired policy stays within twice the raw optimum but can
cost almost twice its own raw run on [three pivots](role-refinement.md).
Opposite orders can retain different twins and lose a literal
meeting. For the first $\ell$ exterior labels below, also keep
each list's first $\ell$ eligible IDs. They contain every global
first-$\ell$ arrival.

In the 39-triple example the meeting optimum and paired cost
fall from 17 and 30 to 8 and 14 with empty expansions charged,
then to 7 and 12 after skipping them. These changes preserve all
23 qualifying bindings. They price delivered events. An index
might still read every alias to discover which ones to keep.

**Theorem 2 (ordered products).** Under Theorem 1, process
the weighted product in source-major order, retaining each
cursor to its last use. The following direct-hit test and
selection rule never use more paired rounds than raw search
through any prefix of this order.

Record the first list that reaches each opposite class. Accept
a direct proof for term $z$ only when that list is finished
or its last returned ID is at least $z$. The list contains
every member of the class. Hence this test agrees with raw
discovery at the earliest raw cut mapping to each retained
depth. At final depth use raw exhaustion to include trailing
deleted events. Call this strictly increasing lift $\lambda_i$
for raw cursor $i$. Literal meetings agree by Theorem 1.

Take the first positive-weight ID of each class. On star, pay
active identities separately and subtract all original diagonal
weight from each class product. If the two chosen IDs coincide
and positive weight remains, add another distinct target of
that class, or another source if necessary. Each class can have
only one such collision. Visit all selected pairs in their
original order, skipping star identities. Credit the whole
remaining cell weight on its first true test. Up to four tests
may share a cell. Even after payment, later tests matter.

**Proof.** For class $c$ at depth $a_c$ let
$L_c=\max_{i\in c}(x_i-\lambda_i(a_c))_+$ over selected
raw cursors of depth $x_i$. If raw uses $d$ rounds and the
guarded query uses $k$, then $k+\Delta\sum_c L_c\le d$.
For equal advances no lag grows. If $k<d$, at least one lifted
final depth reaches its raw final depth, or the preceding raw
pair of cuts would already decide the request. Only the other
lag can grow, by at most $d-k$. If $k>d$, before the last
guarded round one lifted depth must still trail its raw final
depth. Its initial lag was at least $k-d$. That lag falls by
at least $k-d$, and each inactive lag in that class drops by
$k$ or more down to zero. An omitted nonfree pair can advance
at most one selected cursor. Summing from zero proves the
[claim](https://github.com/odysa/triplelight/blob/2572a3d0386668da9d79388d2c21f46e546a9f22/docs/vldb/role-guard.md).
The proof prices no work for constructing the selections.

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

An oriented vertex and previous neighbor or start marker identify
one immutable next cell. Minimize their union over feasible prefixes,
obtaining $U^*$. A [cache-aware schedule](../crj-posting-oracle.md)
delivers hits until a verdict or two misses, then buys both missing
cells. Every solution needs at least one of each pair. Without
eviction the pairs are disjoint, giving at most $2U^*$ purchases.

**Live searches.** With $K\ge2$ cursors, split the smaller factor
into $q$ [strips](../crj-strips.md) of at most $K-1$ columns and
stream one row at a time. Keep exterior exclusions fixed. If the
global optimum spends $U_c$ on columns and $U_r$ on rows, apply
Proposition 1 to its restriction in each strip. This costs at most
$2(U_c+qU_r)$ events. A single cursor can visit the whole graph.

**Query records.** Charge factors, cursors, queues, keys, meeting
IDs, marks and aliases, including [resumption](role-exposure.md).
One-way search minimizes peak by finishing one root at a time.
In paired row order, let $P_i$ be peak records during row $i$,
$F_i$ its final forward records. With one occurrence per source
class and positive-length paths, [retiring](role-retirement.md)
finished rows gives peak $\max_i(P_i-\sum_{j<i}F_j)$.

Visit every cell of a dense product once, preserving partner
order on both axes. Deterministic local visits to disjoint pairs
commute. Let reservations grow monotonically until last use.
Charge both increments before either terminal refund. The offline
problem reduces to [convex budget minimization](https://arxiv.org/pdf/1905.13740#page=16).
Online, serve the corner of the first unfinished row and column.
Extend the row if prior row retentions plus later column charges
cost no more than the symmetric sum. Otherwise extend the column.
With charges revealed only after choosing each cell, this
[rule](https://github.com/odysa/triplelight/blob/e68e708594c001a6c09bab9b8bf9fae10b4eff36/docs/crj-lifetime-balance.md)
costs at most twice the minimum peak. This is sharp for deterministic
policies and excludes temporary workspace.

In a [profile-selected test](../../bench/vldb/unified/radical/results/spans/heads/completion.md)
on an $8\times8$ matching complement, this rule returns weight
275 under 128 KiB. Both straight sweeps refuse. Peak reservations
are 124,750 bytes online and 120,526 with the best order supplied.
Learning that order costs 146,636 bytes.

Outside this model, a reverse cursor can [close](role-support.md)
once exhausted or after reaching every remaining source. Credit
those weights once, then release its witnesses. A [seed](role-seed.md)
needs no map entry until a positive arrival, including an alias return.

**Retained events.** In a separate replay model,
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

**Proposition 3 (replay).** Put $p=\lfloor K/2\rfloor$.
A paired scheduler that clears state after $p$ resident rounds
on the next failed test buys at most $2pD_h/(p+1-h)$ events
for finite $D_h$, $1\le h\le p$.

**Proof.** Each failure forces one of two next tokens. A full
phase plus its triggering failure gives $p+1$ disjoint pairs.
Offline must load at least $p+1$ tokens through the first
boundary and $p+1-h$ more through each subsequent boundary.
The fresh phase suffices for the triggering request by feasibility.
For $m$ resets and $d$ final rounds, the last phase adds at least
$(d-h)_+$, so $D_h\ge m(p+1-h)+d$. With no reset use
$D_h\ge d$. The cost $2(mp+d)$ gives the result. These
[simulations](../crj-eviction.md) price neither metadata nor
CPU for restoring cursors.

### 5.5 Trading a small capacity increase for less replay

**Proposition 4 (threshold sweep).** For $h<K$ set
$m=1+\lfloor 2h/(K+1-h)\rfloor$, $L=m+2$, $B=hL$,
$b=1+\lfloor B/m\rfloor$. An [integer controller](https://github.com/odysa/triplelight/blob/9e5647aee386466bc6247fbe7cf02ddaac60a4e3/docs/crj-heights.md)
uses $O(hL)$ additional words and buys at most

$$
 W\le\left(1+\frac{2(K-2)}{b+2}\right)m(m+2)D_h .
$$

**Proof sketch.** Each token has a height $z_i$, initially zero.
Threshold $t$ from 1 to $m$ selects forward heights at least
$t$ and reverse heights at least $m+1-t$. Each token belongs
to $z_i$ thresholds. Total height at most $B$ guarantees a
fitting threshold since $B/m<K+1$. On failure increment both
next heights. If this exceeds $B$, lower all positive heights
by one and reverse the scan, restarting at the new extreme.
Otherwise continue to the next fitting threshold including the
current one. Truncate before extending.

For offline indicators $a_i$ held fixed across retries, the
potential $\sum_i[z_i(z_i+1)-2La_i z_i+L(L-1)a_i]$ drops at
least two on every repair and lowering. The selected old heights
sum to at most $m-1$ and offline has at least one token in the
pair. At total height $M>B$, lowering changes potential by at
most $-2M+2Lh\le-2$.

Each final live token contributes at least two. For $T$
repairs, $F$ lowerings and $Q$ final live tokens, charging
offline insertions and deletions gives
$T+F+Q\le A=m(m+2)D_h$. Each lowering removes at least $b$
height units, hence $bF\le2T$. In each sweep the side with
rising cutoff buys at most one token per nonterminal repair.
The other accumulates at most $K$ per complete sweep, or $Q$
on the unfinished one. Thus $W\le T-F+KF+Q\le A+(K-2)F$.

**Proposition 5 (limit of this controller).** With
$K=\lceil(1+\epsilon)h\rceil$, $0<\epsilon\le1$, the
$O(\epsilon^{-2})$ dependence is tight for this sweep.
For even $n\ge4$, $h=2n$, $K=2n+1$, a [fixed stream](sweep.md)
on empty lists rotates heights around the cutoffs for $n^2$
passes costing $2n$ events each. A matching and a schedule
certify offline cost $3n+1$. A [second stream](bypass.md)
forces quadratic dependence even with delayed purchases and FIFO
retention of evicted suffixes. For other deterministic policies
the [paging lower bound](https://doi.org/10.1145/2786.2793)
$K/(K-h+1)$ leaves a linear factor in inverse slack open.

### 5.6 Independent oracle

Feasibility excludes the down-set of each maximal false cell
$(i,j)$ by requiring $x_s\ge i+1$ or $y_t\ge j+1$. Keep the
named thresholds and charge successive differences. In a
[closure cut](https://pubsonline.informs.org/doi/10.1287/mnsc.22.11.1268)
place purchased forward thresholds on the sink side and reverse
thresholds on the source side. Charge each forward threshold from
the source and each reverse threshold to the sink. Force each
disjunction by an arc from forward to reverse and prefix closure
by arcs from lower to higher forward thresholds and higher to
lower reverse thresholds. Forced capacity exceeds all finite
charges combined. Thus cuts avoiding forced arcs and feasible
rounded vectors have identical attainable costs.

An [independent replay](../crj-prefix-inspection.md) of cost $W$
inspects $p_v$ events on root $v$. Place unknown direct thresholds
at $p_v+1$ for an optimistic cut and $W+1$ for an observed cut.
Include observed joint witnesses in both. Every unseen witness
extends an inspected prefix, so the optimistic axis covers it.
The observed cut needs no unknown evidence since replay is feasible
at $W$. Refine prefixes extended by the optimistic cut until
costs agree or report an interval. This audit reuses the stored
relation. Separate answer checks validate the graph.

## 6. Evaluation

In §6.2 ratios below one favor the smaller layout. Thereafter
a control-to-treatment time ratio above one favors the treatment.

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

The [billion-triple import](../perf-vldb-wave48.md) processed
577,740 coded triples/s at 7.154 GiB peak RSS. Scratch peak
is unknown. The stored graph has at most 825,288,511 subject–predicate
groups and 305,877,616 distinct objects. These counts
[bound](https://github.com/odysa/triplelight/blob/9314e4d64c9aca4b66ca9f5b313d75ce0a028634/docs/unified-succinct.md)
a succinct image at 8.96 GB. Reusing the 3.09 GB lexical and
manifest allowance gives a conditional **9.607 bytes per triple**.
This calculation assumes stable term IDs. A build at this scale
remains unverified.

The [layout experiment](../shared-layout-study.md) used three
synthetic fixtures, 17 choices and two mirrored builds apiece.
All 2,856 responses matched generator equations. Before each
launch, `mincore` reported no resident pages for the six store
files. Each worker served one first request and five repeats.
Startup could load pages. Device caches were uncontrolled.

**Table 1. Filtered references relative to local POS.** Each
column divides the filtered value by the local value. Reads
include startup. HTTP times sum per-query medians. Peak is
the largest HTTP worker RSS observation, separate from disk.

| Fixture | Store | Reads | First | Repeat | Peak |
|---|---:|---:|---:|---:|---:|
| WatDiv-like | 0.851 | 1.000 | 1.002 | 1.044 | 0.998 |
| BSBM-like | 0.895 | 1.271 | 1.100 | 1.008 | 1.015 |
| LUBM-like | 0.935 | 1.034 | 1.012 | 1.008 | 1.005 |

**Figure 3. Five POS layouts on the BSBM-like fixture.**
Each connected set shows a separate Pareto frontier over file size
and one cost. Open points are dominated. Lower and left are better.
HTTP ratios use the local time at the same cache stage.

| Layout | POS MB | Reads MiB | First | Repeat |
|---|---:|---:|---:|---:|
| Filtered | 6.399 | 89.14 | 1.100 | 1.008 |
| Shared | 8.568 | 84.29 | 1.073 | 1.013 |
| Partial | 11.673 | 95.44 | 1.072 | 0.991 |
| Priced | 16.447 | 83.61 | 1.077 | 1.020 |
| Local | 16.538 | 70.15 | 1.000 | 1.000 |

Figure 3 isolates POS under `a3355c41` on 9.21 million triples.
The other three indexes occupy 66.26 MB, the dictionary and
manifest 13.71 MB. Shared borrows consecutive intervals. Filtered
allows intervening predicates. Priced limits reference reads,
and Partial also prices partial endpoints.

Filtered removed 10.14 MB but increased first HTTP time in
both passes, from 335 to 369 ms on pooled medians. Repeats
added no worker reads. Their ordering depends on aggregation.
Filtered was faster on repeat sums in both passes separately,
yet 0.8% slower after pooling the ten repeats per query.
The other fixtures did not reproduce the large read penalty.
The [frontiers](attribution.md) describe observations.
Read counters include read-ahead and startup. The logs cannot
attribute them to a particular donor.

A [four-order SP²Bench study](https://github.com/odysa/triplelight/blob/e0e2d4098b5511db57ba9f94057676599452c35b/bench/results/system-sp2-v1/README.md)
separates another interaction. At one million triples, adaptive
coding accounted for 83% of saved bytes. Sharing alone saved zero.
The combination saved an additional 73 kB. At all three scales
together, 944 of 1,224 primary attempts verified. Separate
expression tests found discrepancies in both releases.
[SP²Bench](https://arxiv.org/abs/0806.4627) has no variable-length paths.

### 6.3 Do packed sources and reused joins reinforce each other?

We first ran the [example](example/README.md) from SPARQL on
two disk layouts. All 48 calls on two graphs, four texts and
three policies returned the enumerated counts. With the path
policy enabled, all 24 independent cases used the product.
All eight coupled cases used explicit pairs. Packed intersection
declined all eight three-list requests on these tiny graphs.
We then added subjects private to one restriction. They lengthen
the lists without changing a single contributing binding. At the
default floor of 512 the reader accepted eight of 20 padded
images, against 16 at a floor of 32.

**Figure 4. The running query at the admission boundary.**
All quantities are bytes. Index covers four files. First and
repeat measure application index reads after opening one snapshot.
Reserved is peak operator memory excluding shared caches.
Cursor, Stream and Retain all use weights. The latter two build
packed postings and only Retain keeps them for reuse.

| Layout | Policy | Index | First | Repeat | Reserved |
|---|---|---:|---:|---:|---:|
| Ordinary | Default | 9,360 | 2,259 | 0 | 2,176 |
| Ordinary | Cursor | 9,360 | 2,394 | 0 | 11,728 |
| Ordinary | Stream | 9,360 | 4,493 | 3,140 | 11,728 |
| Ordinary | Retain | 9,360 | 4,493 | 0 | 11,728 |
| Shared | Default | 3,184 | 832 | 0 | 2,176 |
| Shared | Cursor | 3,184 | 805 | 0 | 7,168 |
| Shared | Stream | 3,184 | 1,511 | 979 | 7,168 |
| Shared | Retain | 3,184 | 1,511 | 0 | 7,168 |

Figure 4 shows the preregistered primary case, 1,555 triples
with 512 terms on the shortest list. Both layouts add an
8,701-byte dictionary and a 170-byte manifest. Each plan read
1,453 dictionary bytes at first and zero on repetition. Sharing
made the weighted cursor the sole undominated plan on index
space and both read counts. It cut rows crossing operator
boundaries from 37 to three relative to Default, but more than
tripled peak reservations. Retain fetched 711 donor bytes and
hit three postings on repetition. Cursor already needed no
repeat reads.

Across 24 images and eight policies with a 32 MiB cache,
all 384 owned results agreed over two passes. A second collection
reproduced all non-clock fields. With weights and path strategy
fixed, automatic list access chose cursors on 12 first passes and
attempted packed intersection on 12. Four attempts declined.
Every accepted one read more index bytes than the cursor.
This diagnostic tests admission and reuse, without assuming a
cold device or inferring a latency change.

A separate [joint experiment](../packed-joint-gcp.md) tested
layout and join choices on 700,997 generated triples.
Revisions `2f8e0620` and `a3355c41` shared one N2 boot with statistics enabled,
two process starts in mirrored order, two warmups and seven timed
calls per query per start. Layouts ran sequentially with uncontrolled
page residency. A generator checked typed bags. A separate decoder
checked 14,019,940 rows over four orders against V5.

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

The combined store and full join beat the frozen control on
all 19 HTTP medians and 18 of 19 per embedded interface. The
ablation changes the interpretation. Holding the join fixed,
combining storage options saved 55% over V5 but increased the
HTTP and ID sums. The large HTTP reduction already appeared
when only the join policy changed on V5.

Why did the storage saving buy so little query time? In a separate
diagnostic pass the full policy logged packed tail actions on
18 of 19 texts for every layout. Of 114 actions per layout, 103
hit resident tails. On six source-sensitive queries with combined
storage, direct packed reads cut streaming HTTP time from 9.85 to
5.95 ms. With reuse enabled, the same switch moved 2.79 to 2.82 ms.
Once reuse removes repeated decoding, less work remains for a
direct reader to save. The diagnostic counts establish activation
on their own pass only.

**Do the gains survive complete responses?** A
[registered study](attribution.md) crossed storage and search on
eleven synthetic graphs. All 42,395 assigned requests succeeded,
including 1,373 diagnostics. On the two held-out graphs, the
compact layout and packed product gave warm HTTP ratios of
6.38 and 10.34 against the main release. These are geometric
means over nine texts, each priced by paired medians from two
process starts. The larger graph has 18,105 triples and just
four warm calls per arm per text. Its intersection SELECT
ratio was 0.98.

On that graph the weighted count went from about 4.4 s to 6 ms.
The 720-fold ratio compares releases. Within the candidate, a
factorial comparison against a control already computing weights
gave a ratio of 8.84 across all three changes. Averaging matched
ratios geometrically across the other two choices gave 1.04 for
storage, 1.05 for packed access and 8.27 for product scheduling.
Separate probes help explain the last effect. Product scheduling
examined 9,674 of 235,800 pairs with the same 48,100 traversal
events as the plan testing every cell. Only two of the nine
candidate probes used weights.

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

Adding a witness label rescued the two large decoys, yet
slowed HTTP on the smallest common hub in all three blocks.
On 54 held-out inputs including six ineligible controls, the
[cache-aware schedule](../crj-posting-experiment.md) of §5.4
cut seeks from 149,682 to 11,022 but saved only three event
deliveries. Geometric mean ratios were 0.981 in Rust and 0.995
over HTTP. The scheduler still paid for delivery and directory
maintenance.

### 6.5 Can the work comparator be trusted?

Does minimizing roots suffice? In a loopless directed clique on $n$
vertices, demand $(s,s)$ then $(s,z)$ for each vertex under positive
closure, where $z$ has only an isolated loop. Omitting any forward
root requires its reverse counterpart and $z$, so the unique minimum
cover uses all forward roots. Each must exhaust, costing $n^3$ in
total. Paired meeting takes $2n+4$ with identical neighbor order.
The diagonal searches meet on their first edges and two rounds
exhaust $z$ once. At $n=256$ both [engine interfaces](https://github.com/odysa/triplelight/blob/503eb525fe9353748fd944963ac4947a74a6c5a1/docs/crj-native-cover.md)
confirmed 16,777,216 versus 516 events. Across 48 eligible
synthetic replays at 32 MiB the cover beat meeting half the
time, yet spent over a hundred times as many events in total.

A [sparse product oracle](https://github.com/odysa/triplelight/blob/4764b3e2d78d277f9cbc7d94305312da65908223/docs/crj-rectangle-proof.md#exact-offline-cuts-for-products-with-exceptions)
agreed with the Cartesian cut and independent branching on 17,360
cases. With one exception on a product of over a billion pairs,
it needed fewer than 200,000 directed arcs.

The [cut matched enumeration](../../bench/results/crj-theory/exhaustive.json)
on 160,000 two-by-two monotone instances. Across 3,530,026 states
and all pivot orders the worst ratio reached two. Separate
[graph checks](../crj-theory.md) cover all 512 three-node digraphs
for both path forms.

Does a mixed choice ever help on real data?
On [compact YAGO](https://github.com/odysa/triplelight/blob/41722375733cd0c1528ffb6fc520643b3a00ad0b/bench/results/system-yago-v2/README.md),
mixing directions beat both pure optima on none of 32 initial
shapes. Seeking shared ancestors then produced three such cases
among 20, or 18 allowing interior meetings. These are examples
selected to expose the mechanism.

[Dynamic enumeration](../crj-eviction.md) also agreed on 16,176
checks. With four offline slots and five online the worst
observed ratio among 3,866 feasible streams was 4.3. The much
larger [adversarial gap](sweep.py) in Proposition 5 shows why
small examples alone cannot validate replay under a cap.

### 6.6 What reaches the operator on WDBench?

An [instrumented sweep](../crj-corpus.md) at `25b1457a` recorded
280 path decisions in 240 of 2,658 queries. Ten qualified
for bound-pair search. All came from the 539 conjunctive
path queries. Nine completed under standard limits.
These nine took 13.90% of successful control time for IDs and
13.12% for HTTP.

The denominator matters. Wall time for **all ten** requests,
including the timeout, accounted for 3.80% and 1.92% of the
respective control jobs. Even erasing those intervals entirely
would speed up the HTTP job by only $1/(1-0.0192)\approx1.02$
if the rest stayed fixed. This calculation holds the query
producer, coverage and restart history fixed. An earlier
failure can hide a potential dispatch.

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

Each run returned 8,880,047 rows across the same 1,211 queries,
including 110 empty answers. Our [replay](rescore.md) credits
[Jena](../perf-vldb-wave75.md) with 1,065 matches, then HDT with
eight more after removing the overlap on `/234`. An
[independent HDT evaluator](https://github.com/odysa/triplelight/blob/41722375733cd0c1528ffb6fc520643b3a00ad0b/bench/results/wdbench-hdt-tail/README.md)
matched all remaining 138 completed bags (656,254 rows).
For `/526`, IDs supplied only the correct count of 1,193,507 rows.
HTTP hit the byte cap with count unknown. Its HDT reference
normalizes one blank node. Each job rejected 44 other answers for
unsupported blanks.

Would more memory help? After [calibration](output_limits/calibrated.md)
and two follow-up counts, independent evidence places 1,139
answers above 100,000 rows. A 768 MiB path counter failed.
A [post hoc diagnostic](output_limits/path-union.md)
at 1,280 MiB matched 24 controls. Its 384 other lengths add
77 exclusions. [Eight identities](output_limits/path-equalities.md)
add one. On 73 [dependent OPTIONALs](output_limits/wildcard.md),
69 exceed the cap, including 17 already counted. All 52 additions
are memory refusals. In 51, a missing parent leaves a variable free
to bind across the graph. With 1,269 row exclusions and 29 smaller
answers containing unsupported blanks, at most 1,360 could match.
Snapshot arithmetic lowers that ceiling to 1,330.

**Figure 5. Delivery limits on WDBench.** Bars show shares of all
assignments and of memory refusals in each meeting sweep. Over
denotes independent evidence above the row cap. Extra adds cases
supported only by the snapshot. Blank counts independently witnessed
under-limit blanks. Other includes eleven refusals within the row
limit and cases without a conclusive classification.

| Cases | Typed | Over | Extra | Blank | Other |
|---|---:|---:|---:|---:|---:|
| Assigned | 1,211 | 1,269 | 30 | 29 | 119 |
| Memory | 0 | 628 | 30 | 1 | 93 |

Aggregation changes this constraint. On seven disconnected
OPTIONAL queries that exceeded memory, HDT enumerated 82,508,043
component occurrences. Pairing them within each query yields
744,927,942,087 rows in total. All seven exceed the cap, one
even though both components fit. [Nine plans](../../bench/vldb/wdbench/factor_hdt.md)
returned the correct integer on all 47 derived counts, including
these seven. The original SELECT score stays unchanged.

Among 1,211 matched cases, 541 ID and 728 HTTP clocks increased.
Geometric means of the paired ratios were 1.229 and 1.004.
The ID jobs each used a single worker and reached the 12 GiB
cgroup limit. HTTP required 532 and 533 starts. Process order, page
history and the timing of failures differed between jobs. In
`c2rpqs/143` the timeout became a cap on 709,993 rows. That change
accelerates the job without adding a completed answer.

[Ten further sweeps](attribution.md) used forward, reverse,
degree-based, independent and shared paired search per interface.
All verified the same 1,211 answers. The six HTTP policies
improved the geometric mean on the nine observed completions
by factors of 1.89 to 4.01. With the other 1,202 clocks fixed,
even 4.01 contributes only $4.01^{9/1211}=1.010$ overall.
All six ratios fell below one on the others. The largest ID
ratio, 1.319 for the degree heuristic, included a ratio of
1.308 outside the nine. If all ten observed cases took zero
time and every other control clock stayed fixed, typed p99 could
fall only to 3.417 s for IDs and 3.062 s for HTTP. Meeting fell
below both [floors](attribution.md). Reproducing all three exact
typed quantiles requires changing at least 39 other ID times and
three other HTTP times. One sweep per policy cannot establish why.

A [wide replay](https://github.com/odysa/triplelight/blob/6178647dce6993ab8e6a47678ee02f2952796d75/bench/vldb/crj/bounded_replay.md)
outside these caps exposes why counts alone are unsafe. For
`/526`, 1,187,285 mappings become 1,193,507 rows. Recording
4,715 keys of weight above one restores 6,222 extra copies.
Every other surviving key passed a positive test, so a complete
exception list implies unit weight there. The reservation peak
fell from 176,159,704 to 81,425,784 bytes. The typed comparison
normalized a single blank-node label. The full sweeps above
remain incomplete on this case.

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

For `/143`, [shared fan prefixes](https://github.com/odysa/triplelight/blob/44e509f319fba01cfd56dd35ea0681dfe647f6f9/docs/crj-fan-prefix-proof.md)
cut 15,207,731 positions to 2,815,825 calls at unchanged traversal
work. Eleven of 32 attempts still exhausted memory. Changing the
[producer](../crj-corpus-extensions-results.md) raised completions
from nine to thirteen on fifteen selected queries per pass.
At [wider limits](https://github.com/odysa/triplelight/blob/9e5647aee386466bc6247fbe7cf02ddaac60a4e3/docs/crj-corpus-v3-results.md),
627 of 660 attempts matched HDT, 30 exhausted memory and three
timed out. None changes Table 4.

### 6.8 How do smaller indexes change query costs?

A smaller index can improve p99 and still make a workload much
slower. We sampled 100 million triples systematically from the
full SPO stream, preserving term IDs while changing degrees.
Table 7 charges index bytes only. The full graph's 3.09 GB
dictionary and manifest cover a different population. We built
no separate dictionary for this sample. We used one thread on
one GCP boot. A and B store four and six orders, C can share
subjects, D maps coordinates, E stores strips, F factors stars
and G groups roles.

**Table 7. [Ordered operations](https://github.com/odysa/triplelight/blob/64a9d1534effeef6bf851f6541a3358083d15e00/bench/results/unified-scale-01/README.md) on 100 million triples.**
Each column takes the worse of two starts in opposite order.
B/t includes navigation. Build gives seconds from coded input,
RSS peak GiB. Warm p99 in ms and sum in seconds cover 697 ID
calls. Scan counts completed checks of 58 additional scans.
F runs missed one mixed check, so we withhold both clocks.

| Layout | B/t | Build | RSS | p99 | Sum | Scan |
|---|---:|---:|---:|---:|---:|---:|
| A | 20.759 | 120.5 | 2.32 | 72.4 | 0.856 | 2 |
| B | 31.877 | 186.1 | 2.35 | 72.6 | 0.799 | 2 |
| C | 20.759 | 121.4 | 2.34 | 71.6 | 0.867 | 2 |
| D span | 5.918 | 117.9 | 5.91 | 54.2 | 58.742 | 0 |
| D fixed | 5.918 | 117.3 | 5.91 | 52.6 | 58.384 | 0 |
| E | 11.693 | 60.1 | 4.65 | 363.7 | 5.429 | 0 |
| E fold | 10.637 | 69.6 | 4.55 | 76.0 | 1.421 | 0 |
| F | 20.148 | 76.4 | 11.85 | 171.2 | 2.145 | 0 |
| F runs | 19.182 | 96.2 | 10.91 | -- | -- | 0 |
| G rank | 5.222 | 217.2 | 4.94 | 9823.4 | 98.169 | 0 |
| G joint | 5.362 | 203.5 | 11.16 | 10606.0 | 116.313 | 0 |

D fixed beat A at p99. Four calls above that rank each emitted
2,975,397 IDs. They took over 99% of D fixed's warm time
on both starts. E fold saved 48.76% of A's index and built
1.73 times as fast, but nearly doubled build RSS. G rank was
smallest and took over 98 seconds on one warm batch.

All 22 builds completed. Of 30,668 planned mixed calls, 29,274
ran and matched. The separate 180 s scan checks finished on
both starts only for A, B and C. Requiring those checks leaves
A and B on the [frontier](attribution.md) for index bytes,
build time, peak RSS, sampled scratch, cold and warm sums.

A separate [streaming build](https://github.com/odysa/triplelight/blob/3e60ef5095c029c49d4297ca3c00b4d74bfcd70c/bench/results/unified-stream-01/README.md)
reproduced the F runs image at 2.11 GiB peak RSS, leaving
435 MB of scratch. Its bounded check declined after 666 s.
Full verification then took 1,401 s. Four streaming strip
builders each stayed below 47 MiB RSS. Their 24 scans and
480 probes matched an independent sort by count and 64-bit
fold. These single starts omitted Table 7's mixed workload.

For a size comparison including terms, we used 1,001,790 triples
from expanded [YAGO](https://doi.org/10.1145/3626772.3657876).
A single compressed order was smaller than D or E but decoded
over 48 million triples on [106 positive operations](../../bench/results/unified-yago/README.md),
against 152 for either alternative.

On the same IDs, [alphabet cuts](role-components.md) reduce the
18.26 MB total for D to 13.79 MB. Separate roles save 0.76 MB,
then packing the dictionary saves 1.35 MB. The resulting
11.66 bytes per triple include 9.08 MB dictionary, 2.60 MB index
and a 170-byte manifest. Compact YAGO still needs 12.30 bytes
per triple. These experimental components passed 148 of 152
primary requests per view. One query accounted for all four
memory refusals on each.

**Table 8. Search after grouping.** Each pair of columns gives
the exact minimum and paired cost with literal meetings.
R means raw, J joint and S separate roles with the live marks of
Theorem 1. The last six rows cover both YAGO views. They coincide
for four predicates. Labels differ on compact C and expanded E.

| Panel | R min | R run | J min | J run | S min | S run |
|---|---:|---:|---:|---:|---:|---:|
| Skew | 30156 | 49602 | 30156 | 49602 | 30093 | 49602 |
| Citations | 326490 | 599162 | 320504 | 587662 | 318670 | 584048 |
| GO | 416 | 832 | 400 | 800 | 384 | 768 |
| Type | 127 | 254 | 121 | 242 | 119 | 238 |
| Label C | 118 | 236 | 33 | 66 | 33 | 66 |
| Label E | 48 | 96 | 32 | 64 | 32 | 64 |
| Subclass | 348 | 696 | 348 | 696 | 322 | 644 |
| Location | 91 | 182 | 57 | 114 | 57 | 114 |
| Neighbors | 209 | 418 | 196 | 392 | 172 | 344 |

Each [panel](role-refinement.md) repeats the first of sixteen
evenly spaced predicate edges for a weighted $17\times17$ product.
Reverse BFS checks distances. Separate classes beat joint classes
on nine minima and eight paired runs. On ten YAGO panels direct
proofs tied meetings for both separate-role costs.

The [positional reader](role-exposure.md) completed 1,056 of
1,068 attempts. [Retiring](role-retirement.md) each one-way
cursor rescued the twelve reverse skew scans, using at most
1,256,563 of 4,194,304 records.

Storing minima lowered counts in all 156 meeting
configurations yet raised [occupied bytes](role-worker.md) in 35.
[Vector conversion](role-vector.md) raised 16 peaks
despite equal or lower steady capacity.

On a weighted [stress case](https://github.com/odysa/triplelight/blob/2572a3d0386668da9d79388d2c21f46e546a9f22/docs/vldb/role-guard-forecast.md)
immediate credit predicted 257 paired rounds. Delayed credit
matched raw search at 130. On a star product, selected
IDs took nine meeting rounds and raw fallback took 8,536.
Both counted 113,476.

A [native YAGO run](https://github.com/odysa/triplelight/blob/71e1a41d1e7567f2569d7a20c9f98ba5ddb75388/bench/results/system-yago-v7/README.md)
verified 27,956 requests. On expanded YAGO the geometric mean
control-to-bundle time ratio was 1.121 for IDs and 0.939 for
owned terms. No first-pass ID diagnostic there used packed
intersections, CRJ or weighted counting. The bundle offers
no evidence of an individual operator effect.

### 6.9 External controls

On seven small training graphs, [two HTTP studies](https://github.com/odysa/triplelight/blob/e5fc776bad91cfdd732ad1fdbfa9045b7fdf3177/bench/results/system-peers-01/README.md)
tested two TripleLight builds, Oxigraph, Fuseki, QLever and
Virtuoso. No case passed on all six with the first client.
After transport and metadata repairs, the geometric mean
base-to-candidate latency ratio was 2.177 on 54 paired cases,
with nine losses. Count datatypes and path multiplicities
still differed across engines. Just eight of 63 cases passed
on all six engines, including six intersection SELECTs.
The ratio fell to 1.226 on that subset. These data cannot
rank the engines overall.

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
[Ren and Wang](https://www.vldb.org/pvldb/vol8/p617-ren.pdf#page=5)
group equivalent vertices for exact matching. Section 3.4 prices
the remaining endpoint maps.
[Graph grammars](https://doi.org/10.1016/j.is.2018.03.002) support
reachability directly. [Fan et al.](https://doi.org/10.1145/2213836.2213855)
compress relative to a query class. Theorem 1 retains certificates
even at intermediate cuts under a common ID order.

Our directory question is related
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

Each failed test reveals two alternatives, as in [paging with
request sets](https://cs.idc.ac.il/~tami/Papers/tocsReqSet.pdf#page=12).
[Positive body chasing](https://arxiv.org/pdf/2304.01889) permits
fractional moves. To restore integral prefixes, a
[reduction](chasing.md) exposes predecessor clauses, sorts along
each chain and rounds with opposite thresholds on the two sides.
For $h\le K<2h$ it gives $O(\delta^{-2}\log(8/\delta))D_h$
purchases, $\delta=(K+1-h)/h$. Thus prior work plus rounding
already gives a constant for fixed positive augmentation. The
[comparison matrix](novelty.md) records further precedents.

## 8. Limitations and conclusion

Equal directed neighborhoods let a search suppress arrivals
while preserving meetings at every pause and the offline bound.
Waiting for the chosen ID also protects paired work. Both bounds
exclude the costs of compressed access and resident cursors.

On expanded YAGO most storage savings preceded role grouping.
On synthetic products the main latency gain survived with the
original layout. Of 2,658 WDBench queries just ten reached this
search and 1,211 overall had verified answers. Native SPARQL
produces and consumes weights on two ordered layouts. The class
reader takes weights as input and needs a [joint test](architecture.md)
under the same producer, term decoding, memory and cache state.

## Artifact guide

Run `python3 -B -m docs.vldb.evidence` for the eight tables
and Figures 3–5. See [the example](example/README.md) for
the native workers, original inputs and registration sequence.
Reproducing the [WDBench audit](rescore_full.py) also needs the
[mapped graph](../../bench/vldb/wdbench/README.md) and pinned binaries.
