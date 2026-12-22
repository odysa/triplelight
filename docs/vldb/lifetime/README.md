# Interleaving immutable proof requests with a peak limit

Several independent consumers can request some of the same
prefixes. Holding all of them until the last answer wastes space.
Reserving a fixed amount per consumer can also duplicate charges.
Here a request can name **several** shared objects. Charge each on
its first request anywhere, release its refundable part on its last,
and pay for all overlapping objects before releasing any of them.

We give an exact offline test and recover a schedule. It avoids
enumerating one whole dimension of the usual product of consumed
queue lengths. A stronger test for costs depending only on the
settled state applies to the FIFO stack-up problem. An
[application](playback.md) uses recorded search panels to price
a replay of their proof prefixes.

```mermaid
flowchart LR
    subgraph Before
        A[All k consumed lengths] --> B[One vertex per prefix tuple]
        B --> C[Minimize peak price]
    end
    subgraph After
        D[All but the longest length] --> E[One reachable maximum per tuple]
        F[First and last uses] --> G[Two price profiles over the hidden axis]
        G --> E
        E --> H[Clip predecessor choices to recover an order]
    end
```

## Contract

Queue $i$ contains $n_i$ atomic requests. Preserve its order.
There are no other precedences. Request $t$ of queue $i$ names
a fixed set of objects, possibly empty. Repetitions within a
request count once. Object $v$ has cost $w_v$ and refund
$0\le r_v\le w_v$. A singleton is present for its one request.
The balance $w_v-r_v$ survives forever. Refunds are simultaneous
and occur after all new charges of the request.

Additionally $g_i(t)$ is the private cost after $t$ requests in
queue $i$, with $g_i(0)=0$. At its $t$-th request the private
peak in that queue is $g_i(t)+s_i(t)$, with $s_i(t)\ge0$ known
in advance. Other queues retain their private costs. The
predecessor's settled pressure was already charged. To retain both
old and new buffers during a replacement, include the old one in
$s_i(t)$. All costs in the [implementation](queues.py) are
nonnegative integers. Only addition and comparisons are needed for
the decision theorem.

Hide a longest queue $h$, breaking ties by first occurrence.
Its consumed length is $z\in[0,L]$. Call the other coordinates
$x$, numbered $1,\ldots,k-1$ in increasing order of significance
for enumeration. Let $N$ count input records, including queue
descriptors, object costs and individual references. For the
projected queues let $d_i$ be the number of distinct referenced
objects. Put

$$P=\prod_{i<k}(n_i+1),\qquad
  A=\sum_{i<k} d_i P/(n_i+1),\qquad
  T=\sum_{i<k}d_i\prod_{i<j<k}(n_j+1).$$

A product over no coordinates equals one. With no queues the
empty order costs zero.

**Theorem.** For $k\ge1$, a peak limit can be tested in
$O(N+(kP+A)\log(2+L))$ time and $O(N+P)$ words, including
information to recover a witness. Recovering one schedule takes
$O(1+\sum_i n_i)$ further time and output. For the alternative
objective that charges only settled vertices with no event scratch,
the bound improves to $O(N+kP+(P+T)\log(2+L))$. If each event
names at most $d$ objects then $A\le dkP$ and $T\le d(P-1)$.

Arithmetic, indexing and dense object IDs have unit cost. Mapping
arbitrary labels to dense IDs by hashing uses expected linear
preprocessing. For exact optimization use integer bisection up to
the sum $U$ of all object weights, all per-queue maxima of private
pressure and the largest individual scratch charge. This multiplies
the decision bound by $O(\log(2+U))$. Bisection retains no earlier
state grids.

## Prices of edges into a tuple

For object $v$ the hidden queue's first use is at $\alpha_v$
and its last at $\beta_v$. For an absent object put
$(\alpha_v,\beta_v)=(L+1,0)$. Let $B_v(x)$ denote use on **some**
projected prefix and $D_v(x)$ completion of **all** projected uses,
both monotone predicates. A never-used object is dropped. The
settled price at $(x,z)$ is

$$M(x,z)=g_h(z)+\sum_{i<k}g_i(x_i)
 +\sum_v w_v [B_v(x)\lor z\ge\alpha_v]
 -\sum_v r_v [D_v(x)\land z\ge\beta_v].$$

The price $V_i(x,z)$ of entering from $(x-e_i,z)$ uses $M(x,z)$
with $D_v(x-e_i)$ in place of $D_v(x)$ and adds $s_i(x_i)$.
Similarly a horizontal edge entering $(x,z)$ from $(x,z-1)$
uses $z-1$ in **only** the refund comparison and adds $s_h(z)$.
Thus an object whose first and last references coincide is still
charged. In the settled-only objective both incoming prices equal
$M(x,z)$.

**Ordered edges.** Consider an earlier projected edge into
$y\le x-e_i$ in direction $b$. For any $j<t$,

$$V_b(y,t)-V_b(y,j)\ \ge\ V_i(x,t)-V_i(x,j).$$

Indeed the hidden private change is the same on both edges and the
other private charges cancel. For each object the only possible
positive change is $w_v$ when $j<\alpha_v\le t$ and the projected
prefix has not yet used it. If true at $x$ this is true at $y$.
A negative change of $-r_v$ requires $j<\beta_v\le t$ and an
already completed projected lifetime. If true at $y-e_b$ it
remains true at $x-e_i$. Both arguments apply to the same object
when the hidden queue touches it just once. Summing proves the
claim. With settled costs replace $y-e_b,x-e_i$ by $y,x$.

## One maximum per tuple

For limit $C$ store the largest reachable hidden coordinate
$f(x)$, or $-1$. The set of reachable coordinates can have holes.
Start at the origin and follow horizontal edges up to the first
price above the limit. Process projected tuples topologically.

1. For each nonmissing predecessor in direction $i$, find the
   greatest $j_i\le f(x-e_i)$ with $V_i(x,j_i)\le C$. Discard
   that direction if the set is empty.
2. Take the largest surviving $j_i$, recording both coordinate
   and direction. Equal choices are interchangeable for the peak.
   With no survivor the tuple is unreachable.
3. From that coordinate walk right until the next edge would cost
   more than $C$ or the row ends. Store the resulting maximum.

Accept exactly when the final maximum is $L$. An unreachable
projected tuple is **not** a reason to reject the entire instance,
since another order can avoid it.

**Why a chosen ingress is reachable.** Take a path to the
predecessor's maximum. Replace every hidden position above $j_i$
by $j_i$ and drop the horizontal steps that now do nothing. At
any moved projected step the former coordinate $t$ lies strictly
above $j_i$ and no higher than the predecessor maximum. Hence
$V_i(x,t)>C\ge V_i(x,j_i)$. The ordered-edge inequality shows
that moving this earlier step to $j_i$ can only lower its price.
All horizontal steps that remain are unchanged. The clipped
predecessor path can now take the chosen incoming edge.

Every path to $x$ must last enter its row at a coordinate no
larger than the chosen one. To finish any farther it must cross
the same horizontal edges after that coordinate. This proves
both achievability and optimality at the tuple by induction.
In particular, no claim about arbitrary smaller hidden positions
being feasible is needed. The proof uses only a strict
blocked-versus-allowed implication for ordered projected edges.
It needs no shape restriction on horizontal prices.

**Recovering the schedule.** Start at the final tuple with
bound $q=L$. If the recorded ingress there is $(j,i)$, the
actual crossing after all later clippings is $\min(q,j)$.
Output the $q-\min(q,j)$ horizontal steps in reverse, then step
$i$ in reverse, and continue at $x-e_i$ with that minimum as
the new bound. At zero output the remaining horizontal steps,
then reverse the word. Successive clippings compose by minimum.
Each step of the output is visited just once. The choices array
still costs $O(P)$ words.

## Why event charges need separate predecessor tests

For a common settled price the largest predecessor maximum alone
suffices. All lower maxima give subsets of the same candidate
interval. Applying that shortcut before refunds is wrong.

Use queues $[a,c]$, $[a]$ and $[b]$, hiding the first. Set charges
and refunds to $(3,2),(5,4),(2,2)$ for $a,b,c$ respectively.
There is no private cost. The optimum is five, the price of $b$.
Serve $b$, then both copies of $a$, then $c$. At the projected
tuple after both one-item queues, the predecessor that already
served $a$ reaches hidden coordinate two. It can never serve $b$
for five, since $a$ leaves at least one permanent unit. The
predecessor that served $b$ reaches at most coordinate one, as
$c$ would then cost $1+3+2$. It supplies a feasible ingress.
Forcing the first predecessor raises the computed optimum to six.

This proof assumes fixed requests. A search whose future tape
depends on which competing cursor decides a pair first cannot
be reordered by this argument. Neither state-dependent rebates
nor freely evicting and reacquiring individual objects are
covered.

## Evaluating all crossings

The [sweep](ports.py) keeps two segment trees over $z=0,\ldots,L$.
One supports a rightmost search below a limit in the settled profile.
The other finds a leftmost barrier *above* the limit in the profile
of horizontal incoming edges. Negate the second profile and use the
same minimum tree. Its index zero is never an edge. Both allow
range addition. Each operation takes $O(\log(2+L))$ time.

Precompute the first and last local occurrence of each object per
queue in one scan. At the projected origin form both profiles by
walking the hidden queue once, then build the trees from leaves up.
Keep a scalar offset for projected private costs. Maintain for each
object the number of projected queues that have started using it
and the number that still need it.

* At the first projected use add $w_v$ on $[0,\alpha_v)$ in
  both profiles. Where the hidden queue already opened the object
  there is no change.
* On finishing all projected uses subtract $r_v$ on
  $[\beta_v,L]$ from the settled profile. The horizontal edge
  profile starts that subtraction one step later if the hidden
  queue uses the object and the peak precedes refunds. With no
  hidden use its subtraction applies to every horizontal edge.
* To search a projected edge into $x$, temporarily add $r_v$
  back on $[\beta_v,L]$ in the settled tree for each object
  newly finished in the projected coordinates by this edge.
  Subtract the scratch charge from the search limit. Undo these
  temporary changes before searching any other edge.

Move between tuples by incrementing one coordinate and resetting
less significant ones by unit decrements. Decrement performs the
inverse updates. This odometer takes exactly $P-1$ increments and
at most as many decrements. It invokes the first and last use
lists of coordinate $i$ at most twice per cycle. Hence the updates
in the first two bullets cost $O(T\log(2+L))$. For bounded request
width use
$\sum_i n_i\prod_{i<j<k}(n_j+1)=P-1$.
The final bullet visits each local closing list at most
$P/(n_i+1)$ times, for total length at most $A$. Since $T\le A$,
the claimed edge bound follows from at most $k$ searches per tuple.
For settled prices one vertical search and one horizontal search
suffice, and the last bullet is unnecessary.

Choosing the longest queue minimizes $P$. It need not optimize
the update count $T$ for unequal incidence patterns. At a fixed
hidden axis one can minimize $T$ by ordering positive-length
projected queues by increasing $d_i/n_i$ from least to most
significant. Adjacent exchange compares $d_i(n_j+1)+d_j$ against
$d_j(n_i+1)+d_i$, multiplied by the same product of later widths.
Empty queues are immaterial. The implementation keeps input order
for repeatability. The bound is still exponential in the number of
queues.

## Connections and limits

[Gurski, Rethmann and Wanke, §4.1 and Theorem 4.2](https://arxiv.org/pdf/1509.07278#page=10)
already use the prefix grid, first and last positions, and a
minimum-bottleneck path for FIFO stack-up. With longest length $L$
their processing graph gives $O(k(L+1)^k)$ time. They also study
other representations that can prune many decisions. Here each
request is one bin, each label a pallet with unit charge and refund,
and the price at a state counts pallets with both a consumed and
an outstanding bin. The settled version gives the same objective.
A singleton never contributes to this count. When every label occurs
at least twice the before-refund version also agrees, since a step
can only open or close one pallet and its peak is the larger
adjacent settled count.

[Gurski, Rehs and Rethmann, Corollary 9 and Theorem 5](https://link.springer.com/article/10.1007/s00224-022-10104-w)
characterize the directed path-width of the digraph specified by
these sequences as the optimal maximum active count minus one.
Apply their convention that every type occurs at least twice.
Consecutive duplication of a singleton does not change the
represented digraph. Under this convention the optimum and
a witnessing queue word follow in
$O((N+(k+\log(2+L))P)\log(2+u))$ time for $u$ distinct labels.
This assumes the sequences are supplied. Recognizing the graph,
finding such a representation and explicitly writing a potentially
large family of decomposition bags are separate problems.

The [two-axis proof](../../crj-lifetime-monge.md)
at `35a61da70` clips the hidden coordinate along a single chain of predecessors.
Here the partial order has incomparable predecessors, and the
projected price of withholding a refund depends on the incoming
edge. It suffices to compare earlier edges on the chosen path.
[Bein et al.](https://web.cs.unlv.edu/bein/pubs/pathmongedam.pdf)
study algebraic Monge structure in shortest-path problems, including
bottleneck objectives. We use ordinary additive inequalities
on differences of edge pressures, with threshold reachability on
a product of chains. We claim neither a new FIFO objective nor a
general first result for Monge paths.

## Independent checks

The [tests](test_queues.py) cover all divisions of three requests
among four queues, allowing empty queues. Each request names either,
both or neither of two objects. Both billing rules give 2,560
comparisons against a [full state oracle](reference.py). A further
500 seeded comparisons include repeated labels, unequal weights,
partial refunds, scratch costs and nonmonotone private storage.
For each compare the first feasible integer limit, reject one less,
and replay witnesses at that limit and two above it.
The [panel](playback.md) has a second full-grid implementation that
uses only integer histograms of first and last positions.

```sh
python3 -B -m unittest docs.vldb.lifetime.test_queues
```
