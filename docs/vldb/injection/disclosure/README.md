# Which cache hits can anonymous counters identify?

A historical graph-work ledger records searches, emitted triples, queue
growth, lookups, hits and writes per command. Missing per-entry hit bits
leave ambiguity. The [first analysis](../hydration/README.md) bounded
each command separately. Here we intersect them across occurrences of the
same nested component. This analysis was designed after inspecting the
recorded intervals and before opening the new HDT cache intervention.

### Observation model

Fix a graph with distinct RDF triples and the registered one-branch,
positive product interpreter. Consider a successful query with one
anchored chain and at most one disjoint anchored seed consisting of a
single simple edge or closure. Every edge is a fixed predicate, the first
endpoint is fixed, and all later endpoint variables are distinct and free.
No tests or parallel constraints are present. The key assignment includes
the exact starting term, direction and complete structural signature.

Write $D$ and $d$ for a forward and inverse direct edge. Upper/lower
$S,s$ and $P,p$ denote the same directions of star and plus. Let $L,H,W$
be lookups, hits and writes, $U$ the number of discoveries in the
specified star, and $B,V$ the aggregate searches and visits. Every root
gets one lookup. A miss writes one entry after success. Every child
extension gets another lookup, including hits and zero results. Distinguish
a direct scan that is invoked on a term outside the requested endpoint
role, which issues no graph search. We use only authenticated
cardinalities and anonymous key equality, excluding RDF terms, numeric
dictionary codes, ordered hit bits, storage-state digests and clocks.

### Three exact restrictions

**Role-compatible two-hop chain.** In $dD$ or $Dd$, with no hits
anywhere, the first direct call returns $d=L-2$ endpoints. Each second
call has the required RDF role by construction. Both fixed predicates
exist because the result is positive. The chain consumes exactly $1+d$
searches and $d+N$ visits for total multiplicity $N$. Subtract these
amounts from the two observed totals. The remainder is exactly the graph
work of the other missed root. This includes the possibility of a
zero-edge identity even when its path predicate does not occur.

**A direct edge, a star, a direct edge.** Allow either direction at
each step. The companion is one direct edge. Write $T>0$ for total
traversals and $U$ for all star discoveries. Since each middle star
includes its starting node once, every discovery in a missed star produces
one terminal lookup. The nested root must miss because a traversal occurs.
Its first-edge degree is $L-2-U$. Require $T=L-2-U$. Every first-edge
value therefore starts an uncached star.

Compare complete occurrences of the same chain satisfying these tests.
The first-edge and star visits form a common constant $X$. Terminal
misses contribute between zero and the full chain answer $N$. An
uncached terminal scan returns its entire multiplicity once, while a
hit suppresses all of those visits. A simple companion of size $M_j$
contributes $b_jM_j$, with $b_j=1$ for a miss and $0$ for a hit. Thus

$$
  V_j - b_j M_j - N \le X \le V_j - b_j M_j .
$$

A known sibling size in one positive product fixes $N$ by division,
and matching products fix their own sibling sizes by division by $N$.
Discard a target bit if there is another occurrence whose two intervals
both miss the target interval. Use the surviving extrema of
$b_j(M_j+1)$ as bounds on omitted visits and searches.

**A star with two direct steps.** Consider $sdD$ or $SDd$ with a
missed root. Suppose an earlier occurrence has only a single positive
direct companion or no sibling, and $U\ge2$. The star predicate is
present. Let $A$ be the number of discovered nodes eligible as an
object in $sdD$ (a subject in $SDd$). The root issues exactly $A$
searches. Its middle call requires the same role. A terminal call always
has its required role. Let $z$ count middle misses at ineligible terms,
with $0\le z\le U-A$. Every write except the root and those $z$ misses
earns one search, even if it is the companion. Therefore

$$
  \delta = B-W+1 = A-z,
  \qquad \delta \le A \le \lfloor(\delta+U)/2\rfloor .
$$

The middle emits $M=L-r-U$ visits, where $r$ counts roots, because
each emission induces one terminal lookup. The star's own visits $C$
are fixed across occurrences, at least $U-1$ and at most $AU$. In
a reference they are at most $V-M$. The terminal contributes between
zero and the known chain weight $N$.

Intersect reference inequalities for the same root. For a target with
a pure star or plus sibling require two traversals, so both roots miss.
Subtracting the nonroot writes now yields the sibling's search count

$$
  B' = B-W+2 - A + z.
$$

Its visits lie in $[V-M-C-N,V-M-C]$. Intersect with the elementary
lower bound from distinct reachable endpoints and the upper search
bound given by the sibling discoveries. Only the indicated constants
transfer. Earlier terminal hit locations need not recur.

### A sharp obstruction with the actual cache hash

For a selected direct anchor of known positive degree $n$, each
successful substitution removes either $0$ or $n+1$ graph events.
No bound on these anonymous observations can improve this interval in
general, even when **every prior command** and its counters are known.

Use three subject anchors $a,b,c$, one predicate, and distinct objects
shared as values but disjoint from all subjects. Each anchor has degree
$n$. Add 2,852 filler subjects with one edge each. Arrange subject-only
lexical ranks as follows. All query strings, answer sizes and graph
cardinalities agree.

| Term | First rank | Second rank | First slot | Second slot |
| --- | ---: | ---: | ---: | ---: |
| $a$ | 356 | 356 | 1,789,758 | 1,789,758 |
| $b$ | 683 | 683 | 1,389,052 | 1,389,052 |
| $c$ | 2,409 | 2,855 | 1,789,758 | 1,389,052 |

All anchors have signature ID 1. These slots follow the unmodified
$2^{21}$-entry hash. Only unqueried subject labels change. Warm the
cache with requests for $a,b,c$, one at a time. Interrupt the middle
request at its final deadline check immediately after writing the result.
This leaves $b$ warm without releasing its scalar answer. Issue the
Cartesian product of $a$ and $b$ with $a$ first. In the first graph,
$c$ displaced $a$ and the final request has a miss followed by a hit.
In the second graph, $c$ displaced $b$ and the final request has a hit
followed by a miss. The two hot anchors have different slots.

The aggregate counts agree all the way through this final product.
Substituting the first anchor saves $n+1$ events in the first graph and
zero in the second. For a random estimate $Y$ based only on those
observations, $|Y|+|Y-(n+1)|\ge n+1$ pointwise. Its worst expected
absolute error is at least $(n+1)/2$, attained by the midpoint. In the
numerical model with unbounded complete counters the construction scales
with $n$. Under fixed work and clock caps the bound applies to the
admitted values. The executable pair uses $n=8$ and forces the first
check of the interrupted command at its end.

This separates exact cardinality knowledge from knowledge of cache
placement. The two source graphs, dictionary fingerprints and cache
state digests differ. The lower bound deliberately excludes those extra
observations and assumes no access to the underlying graph during
estimation.

### Detecting ambiguity when placement is hidden

The physical example concerns one fixed hash function. For this
complexity result change the model explicitly. Use an initially empty,
direct-mapped cache with **five slots**, unboundedly many distinct keys,
and an unknown fixed function assigning each key one slot. A command
contains at most five ordinary anchored degree-one lookups with fresh
variables in fixed order. There is no reordering or structural
deduplication. Report aggregate hits, lookups, writes, searches, visits
and exact size per command. A miss costs two graph events. A supplied
substitution performs the same lookup and installs the correct value on
a miss, saving those events. Slot choices can be arbitrary independently
for each key.

**Claim.** Given such commands, aggregates and a witness placement,
determining whether some other consistent placement changes the saving
of one designated substitution is NP-complete. The witness removes any
need to solve a separate consistency problem. In NP, check it and a
proposed alternate placement by two direct simulations.

Use the NP-completeness of graph 3-colorability
([Garey, Johnson and Stockmeyer, 1976](https://www.sciencedirect.com/science/article/pii/0304397576900591)).
Encode a simple nonempty graph as follows. For each edge $uv$, introduce
fresh vertices $w,a,b$ with edges $wv,ab,ua,ub,wa,wb$. Use only these
edges in place of the original one. Three colors force $u=w$ in color,
which forces $u$ and $v$ to differ. Conversely, a proper three-coloring
extends by assigning $w$ the color of $u$ and $a,b$ the other colors.
Whatever the input, four colors always suffice by giving the originals
one color and the triples $w,a,b$ the three others.

Add distinct vertices $x,y$ adjacent to every transformed vertex but
not each other. Add another vertex $z$ adjacent only to $x$. In five
colors a known placement has $x=y$ in color five, while $z$ may use
color one. A coloring with distinct $x,y$ exists precisely when three
colors suffice for the transformed graph. In that case give $z$ the
color of $y$.

Use one key per vertex and five fresh filler keys. Start with the
five fillers twice in the same order, requiring five hits on the second
pass. This forces distinct slots. For **every** constructed edge $ij$,
including the added edge $xz$, issue $[i,j,i]$ and require one hit.
The preceding command left only fillers. The first two probes miss
and the final one hits exactly when $i,j$ use different slots. Reissue
all five fillers in one command and require two misses. This restores the
invariant and hides which two slots were touched.

Warm $x,z,y$ one at a time, all misses. Finish with $[x,z]$, requiring
one hit. Since $x$ and $z$ have different slots, this is feasible exactly
when $y$ displaced one of them. The designated substitution for $x$
retains the same probe, cache write on a miss and order before $z$.
It saves two events in the supplied placement where $x=y$ in color.
It saves zero in the alternate case $z=y$. The requested ambiguity
therefore decides the original coloring instance. All described counter
sequences are generated by the known placement and have polynomial size.

This argument uses standard graph coloring and cache conflict ideas.
[Petrank and Rawitz, POPL 2002](https://doi.org/10.1145/503272.503283)
studied the hardness of **optimizing** object placement for a given
access sequence. In our inverse question all admissible placements
must preserve each command's observed miss count. The unknown quantity
is the avoidable work of one specified component within a command.
[Monniaux, 2022](https://arxiv.org/abs/2201.13056) discusses cache
reachability over possible program paths. We fix the exact command
order and vary the placement. We make no claim of priority for the
coloring principle, and the complexity statement does not transfer to a
known dictionary hash, bounded identifier range or a fixed RDF instance.

### Analysis structure

```mermaid
flowchart LR
  A[Prior per-command bounds] --> B[Whole chain and direction checks]
  B --> C[Identify equal anchored subtrees]
  C --> D[Intersect visit and role restrictions]
  D --> E[Refined retrospective bounds]
  A --> T[Generate synthetic same-counter traces]
  T --> F[Fixed physical hash ambiguity]
  T --> G[Five-slot hidden placement proof]
  E --> H[Separate optional check against V7]
```

[Reproduction and numeric results](../../../../bench/results/wd-product-probes/disclosure/README.md)
