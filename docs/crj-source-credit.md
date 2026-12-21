# Reusing a fixed source edge in a competitive reachability count

A mandatory triple pattern `?s p A` proves a useful fact before the
closure `?s p+ ?t` runs. Every source reaches the **same** term $A$ by
one edge. A reverse traversal reaching $A$ can therefore settle a whole
target column. A single additional forward traversal rooted at $A$ can
settle many columns. How much ordinary work should we risk to obtain
that second capability?

**Result.** For two prefix comparators defined below, the achievable
simultaneous worst-case ratios $(\rho,\sigma)$ are exactly

$$
 \sigma\ge3,\qquad \frac{2}{\rho}+\frac{1}{\sigma}\le1.
$$

Here $\rho$ compares against ordinary forward and reverse cursors with
source credit. The stronger comparator for $\sigma$ may also buy a
shared continuation. A deterministic scheduler attains every boundary
point. The lower bound holds also in expectation for always-correct
randomized algorithms on fixed inputs. In particular, insisting on factor
2 for the ordinary comparator precludes any finite factor against the
stronger one. This is a sequential reveal model. An indexed seek for a
particular edge can invalidate the lower bound.

[The implementation](../bench/vldb/crj/oracle/credit.py) is a research
counter. [Measurements](../bench/results/system-yago-v4/) include all 56
real query shapes, the sharp synthetic cases, comparisons with the paid
marker model and every observed event regression.

```mermaid
flowchart LR
  subgraph Before
    L[Source keys] --> F[Forward arrivals at A]
    R[Target keys] --> B[Reverse arrivals at A]
    F --> P[Credit only after both reach A]
    B --> P
  end
  subgraph After
    S[Verified source edge to A] --> U[Immediate target A]
    S --> V[Reverse hit at A]
    S --> Z[One continuation from A]
    U --> K[Retire entire unpaid target mass]
    V --> K
    Z --> K
    C[Unresolved cells] --> Q[Paired ordinary rounds]
    Q --> H[Shared prefix quota]
    H --> Z
  end
```

## Certificate and cost model

Use one immutable active graph, predicate, orientation and adjacency
order throughout. $S$ and $T$ are the distinct keys of independent
source and target factors, with positive integer multiplicities $a_s$
and $b_t$. Charge one count contribution $a_s b_t$ for a reachable
pair. Distinct paths never multiply this contribution. The direct edge
$s\to A$ must hold for **every** $s\in S$ in that same orientation.
An inverse path requires the correspondingly reversed edge. The
[fixture check](../bench/vldb/crj/oracle/rectangle.py) revalidates this
precondition outside the priced run. The reference requires a proof
from the input factor. A class guess or an optional binding is insufficient.

The traversal question starts after the outer patterns are evaluated.
Their cost and the fixture check are excluded. Given a source witness,
$t=A$ is positive immediately, even for a positive diagonal, where the
witness itself is a self-loop. Two variable endpoints under star have the
usual free identity decision by active-graph membership. See the
[SPARQL 1.1 semantics](https://www.w3.org/TR/sparql11-query/#PropertyPathPatterns).
These rules target a global `COUNT(*)`. Projection of payload, distinct
aggregates, unbound endpoints, arbitrary path expressions and predicates
correlating the two factors need separate rules.

Each ordinary source and target owns its own deterministic resumable
BFS, $F_s$ and $R_t$. The optional shared cursor $Z$ starts at $A$ in
the forward orientation. A returned neighbor costs one event and so
does a list end, including an empty one. Roots, queues and visited sets
survive suspension. An arrival always requires a nonempty walk. Opposite
roles at the same ID have distinct tapes. If $A$ also occurs as a source,
the shared cursor and its ordinary source cursor have distinct budgets,
even though their forward tapes coincide. All required prefixes are retained.
Eviction and cross-root cache discounts are outside these charges.

A paid prefix decides a cell by any one of the following rules.

1. An ordinary traversal discovers its opposite endpoint or exhausts.
2. $R_t$ reaches $A$. For all sources concatenate the known first edge
   and the path from $A$ to $t$ just proved.
3. If enabled, $Z$ reaches $t$. This is the same concatenation with
   a different paid prefix.

A miss or exhaustion of $Z$ alone never certifies a negative. Ordinary
interior meetings are omitted to isolate the source witness. The
[previous experiment](../bench/results/system-yago-v3/) charges forward
arrival at $A$ separately and uses a different comparator.

Let $O=\sum_s x_s+\sum_t y_t$ be the total ordinary prefix length and
$z$ the shared prefix length in a feasible offline assignment. A prefix
is purchased once per role and root, and shared by all incident cells.
Minimize $O$ subject to $z=0$ to obtain $\mathrm{OPT}_0$. Minimize $O+z$
without that restriction for $\mathrm{OPT}_*$. The oracle knows the
future tapes but must pay a feasible prefix set. The online algorithm
sees only past events and the explicit free facts. The upper bounds
allow arbitrary choices of undecided pivots.

## Exact oracle without expanding negative pairs

Compute the ordinary cut after removing $t=A$. For any remaining pair a
reverse threshold is the cheaper of its ordinary direct-or-exhaustion
threshold and the first reverse arrival at $A$, if present. An occurrence
of that arrival implies positivity for the whole column. Consequently all
true negatives retain their original exhaustion clauses. The
[sparse rectangle cut](../bench/vldb/crj/oracle/rectangle_cut.py)
represents positive pairs and free exceptions explicitly, compressing
each remaining interval of negatives as before.

For the stronger comparator consider $z=0$ and each distinct first
arrival at a demanded target on the tape from $A$. At each candidate,
delete columns already proved by this tape, solve the remaining ordinary
cut, and add $z$. Between consecutive candidates the set of removed
columns is constant and the shared price only increases. The least
candidate cost is therefore exact. For $d$ reached target keys other than
$A$ this requires at most $d+1$ ordinary solves and one enumeration of
the shared tape. There is no claim of a near-linear offline algorithm
for large $d$. The same list gives the price envelope
$\min (O+z/\lambda)$ at any rate $\lambda>0$.

## A factorized schedule

The [counter](../bench/vldb/crj/oracle/credit.py) maintains unresolved
target columns in order. It visits the sources in order and keeps two
sets in the current row. One holds pending columns. The other holds
columns already paid in that row, awaiting restoration for future rows.
Maintain the remaining source weight $M$, including the current row.

When $Z$ discovers a target or a reverse cursor discovers $A$, remove
that column if still live. A pending column receives $M b_t$. A column
already paid in this row receives $(M-a_s)b_t$. A column removed earlier
receives zero. This last rule also handles simultaneous proofs. Retirement
by ordinary exhaustion follows the [factorized count](crj-theory.md).
A completed reverse cursor scans its reached sources from the current
row onward. Forward exhaustion scans reached targets still pending after
any concurrent column retirement. Before moving to the next row, restore
only surviving columns paid in the current row. These actions partition
the count without generating the Cartesian product. Initially $t=A$ is
settled once. Optional disjoint matching probes warm retained prefixes
before the first row. During that phase only full column payments occur.

Given a fixed rate $0<\lambda\le1$, number the ordinary paired rounds
globally from one. Each round buys one forward and one reverse event
on an undecided cell. Before buying round $i$, bring $Z$ up to
$\lfloor\lambda i\rfloor$ events unless exhausted, processing each
column discovery immediately. If this settles the pivot, reconsider
the next undecided cell at the **same** round number. Otherwise buy
the ordinary pair unconditionally. The implementation uses exact
integer division for rational rates. Rate zero omits $Z$.

With constant-time expected dictionaries the resulting count uses
$O(|S|+|T|+W)$ expected operations and words after factors are available,
where $W$ is paid event work. Every inspection with a purchase charges
a distinct event. A preexisting ordinary discovery without a purchase
identifies one distinct opposite key and hence one cell for that cursor.
A preexisting exhaustion retires a row or column. Free diagonals have
at most one cell per key. Each inspected surviving column is restored
at most once in that row. Exhaustion scans charge each arrival once per
completed cursor. No hard memory cap follows. BFS state can still grow
with the reachable graph.

## Simultaneous upper bound

For every feasible offline assignment $(O,z)$ the schedule satisfies

$$
  W\le(2+\lambda)\left(O+\frac{z}{\lambda}\right).
$$

Fix the assignment. Let $q$ be the number of ordinary paired rounds
actually bought. At round $i$, if an ordinary cursor is shorter than its
assigned prefix, charge this round to its next assigned event. Both
cursors advance, so these charges are distinct. Otherwise the only
possible offline proof extends the current shared prefix. The shared tape
cannot have exhausted, and $z>\lfloor\lambda i\rfloor$. Hence
$i<z/\lambda$. Even summed over every pivot, at most $z/\lambda$ rounds
have this second kind of charge. Therefore $q\le O+z/\lambda$.

If the last purchase is an ordinary pair, the number $v$ of bought
shared events is at most $\lambda q$, which proves the bound. If the
last purchase is shared, then $\lambda q<v\le\lambda(q+1)$. When $z\ge v$,
$2q+v\le (1+2/\lambda)z$. Otherwise the last unresolved pivot, just
before buying event $v$, must still have an ordinary assigned event
ahead of its cursor. This event is distinct from earlier charges,
so $q+1\le O+z/\lambda$ and $2q+v\le(2+\lambda)(q+1)$. Zero work needs
no separate assignment. Taking each of the two optima gives

$$
  W\le(2+\lambda)\,\mathrm{OPT}_0,\qquad
  W\le(1+2/\lambda)\,\mathrm{OPT}_*.
$$

The variant `lead` may initially prepay $\lfloor\lambda L\rfloor$
shared events, where $L$ is the size of any matching of nonfree
demands after removing $t=A$. Each matched pair needs a distinct
offline event. Ordinary roots in the matching are disjoint by role,
and each shared event reaches at most one distinct matched target.
Thus $L\le O+z$. For $q<L$, the total is at most $(2+\lambda)L$.
For $q\ge L$, the earlier proof applies because early purchases only
increase the available shared prefix and the quota has caught up.
The trial also retains a simultaneous unit-rate control that always
buys the ordinary pair together with its shared event. The ordinary
injection still applies. Exceptional rounds there satisfy $i\le z$,
so $W\le3(O+z)$.

**Constant shared price.** Without prepayment the same argument permits
any $\lambda>0$ and charges $c>0$ per shared event, allowing several
shared steps before one pair. Replace $W$ by $2q+cv$ to obtain
$(2+c\lambda)(O+z/\lambda)$. For $c\lambda\le1$ the two ratios against
$O$ alone and $O+cz$ are $2+c\lambda$ and $1+2/(c\lambda)$.
The primary experiments use $c=1$.

## Lower bound on ordered RDF tapes

Restrict access to revealing the next event of any of three tapes. A
solver may interleave individual events arbitrarily, even though the
upper-bound algorithm buys ordinary pairs. All three root list lengths
can be given for free. There are no point seeks, block summaries,
auxiliary reachability indexes or other side channels. The input also
gives the two outer factors, graph ID universe, predicate cardinality
and sorted ID order.

Use a single demand and distinct $s,t,A,D$. The outer patterns
`?s p A` and `?t p D` each select one endpoint. Give $s$ a list of
$M$ private dummy successors followed by $A$. Give $A$ another $M$
private successors and $t$ another $M$ private predecessors. Include
$t\to D$. The three dummy sets are disjoint and all dummy IDs are
smaller than $t,s,A$. This base graph is negative. Keep all padding IDs
active, for example with the same unrelated predicate's self-loops
in every instance.

For any observed root prefixes $x,y,z<M$, there are two positive
alternatives with identical observations.

* Insert $s\to t$ as the next neighbor of **both** $s$ and reverse $t$.
  The ordinary optimum is at most $\min(x,y)+1$.
* Insert $A\to t$ as the next neighbor of **both** $A$ and reverse $t$.
  The stronger optimum is at most $z+1$.

The [generator](../bench/vldb/crj/oracle/credit_bound.py) retains the
exposed low IDs in both affected lists and fills the unexposed tails
with high IDs after the inserted endpoint. The forward padding remains
below $A$, preserving the known last edge $s\to A$. Reverse padding is
above both $s$ and $A$. The new edge occupies two list slots, so add one
unreachable compensating edge to preserve predicate cardinality. All
three root degrees, the two binding lists, the active universe and the
exposed prefixes agree. In particular a reverse cursor can see the
shared edge in principle, and our construction controls its rank there.

A deterministic solver on the negative input must spend at least
$N<M$ events. Otherwise a positive alternative has the same history.
At that horizon let $x+y+z=N$. Simultaneous ratios $\rho,\sigma$
imply $x+1,y+1\ge N/\rho$ and $z+1\ge N/\sigma$. Letting $N$ grow
gives $2/\rho+1/\sigma\le1$. The stronger comparator can always buy
the ordinary proof as well, so using $\sigma$ on all three arms gives
$\sigma\ge3$.

## Oblivious inputs and randomized algorithms

The following completion-time argument allows an additive constant
independent of the graph size. Choose a horizon $H$ and width $M=4H+1$.
For each tape $i$ and rank $h\le H$, fix a positive graph in advance.
Place the hidden hit at $h$ on that tape and at $M$ in the coupled list.
Use $s\to t$ for either ordinary tape and $A\to t$ for the shared tape.
These inputs do not depend on the algorithm's random choices.

Run the solver with a common random seed on each input and the negative
graph. Let $T_i(h)$ be the time the negative run reveals its $h$th event
on tape $i$, or infinity if unreached. For every seed on which the solver
is correct throughout this finite family, the positive run cannot finish
before $\min(T_i(h),4H)$. The other occurrence is hidden beyond the
horizon and all earlier observations agree. Always-correct algorithms
have such seeds with probability one. A ratio vector with
$c=(\rho,\rho,\sigma)$ would imply

$$
 \mathbb E[\min(T_i(h),4H)]\le c_i h+O(1).
$$

Take $k_i=\lfloor H/c_i\rfloor$ and $K=\sum_i k_i$. For each seed the
$K$ truncated times for $h\le k_i$ sum to at least $K(K+1)/2$. Earlier
slots are distinct and the common cutoff is at least $K$. The expected
upper sum is $\sum_i c_i k_i(k_i+1)/2+O(K)$. Divide by $H^2/2$ and let
$H$ grow. Writing $B=\sum_i1/c_i$ gives $B^2\le B$, hence $B\le1$.
The same proof with every $c_i=\sigma$ gives $\sigma\ge3$.
No bounded-error claim is made.

For fixed service costs $w=(1,1,c)$ take width greater than
$4H/\min(1,c)$ and $k_i=\lfloor H/(w_i c_i)\rfloor$. Weight completion
times by $w_i$. The selected service intervals have total length
$D=\sum_i w_i k_i\le3H$. Packing completed intervals first and allowing
remaining items the cutoff time gives a weighted sum at least $D^2/2$.
Indeed a completed mass $d$ contributes at least $d^2/2$ and the rest
contributes $4H(D-d)\ge(D^2-d^2)/2$. The expected upper sum becomes
$\sum_i c_i w_i^2 k_i(k_i+1)/2+O(D)$, with the same limiting inequality.

## Relation to prior work and physical limits

The factor-three bound alone is consistent with the three-coordinate
greedy covering analysis of [Koufogiannakis and Young](https://www.cs.ucr.edu/~neal/publication/Koufogiannakis13Greedy.pdf).
[Angelopoulos and Lidbetter](https://arxiv.org/abs/1908.02132) analyze
expanding search in networks, including star domains. The lower argument
uses a familiar [single-machine completion-time inequality](https://doi.org/10.1007/BF01581271).
The contribution examined here is the combination of a sharp simultaneous
comparison, a factorized count using binding evidence, and a realization
of the lower instances as ordered RDF traversals with a coupled second
copy of each hidden edge. No priority claim for the underlying covering
or scheduling principles is intended.

A sorted adjacency list with binary search, an inverse index supporting
random lookup, direct inspection of compressed blocks or extra statistics
can expose a hidden edge much earlier. Even a posting cache changes the
objective because one physical purchase can advance many logical tapes.
The proof concerns logical deliveries on retained deterministic tapes.
Repricing the same schedule by unique postings, bytes, peak memory or
elapsed time requires additional analysis and experiments.
