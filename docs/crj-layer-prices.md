# Certifying the cost of a reachability product from observed prefixes

Suppose each role has bought part of an ordered BFS traversal.
How much of the cost can an omniscient schedule avoid? A lower
bound can be computed from the delivered events alone, even
before every pair is settled. On a width-$n$ product of private
chains meeting at a common hub, a matching of $n$ pairs suffices
both to answer the query and to prove the exact event optimum
for every $n\ge2$. At width one a hidden edge can save one
event. Our bound also certifies that exact uncertainty.

This is an a posteriori bound for the **retained meeting model**.
A role is one distinct source, or one distinct target with reverse
adjacency. An event returns a neighbor or a list end. Each
traversal starts at its root, processes each origin once in FIFO
order, and expands a list completely before moving on. A return
to the root counts as a positive-length arrival without expanding
the root twice. A pair is settled by a direct positive-length
arrival at the other root, a common positive-length arrival, or
exhaustion. One fixed predicate is present. We use plus and the
full product of the two ordered factors. All claims count
role-specific events. Sharing postings physically, arbitrary
seeks, alternative path inference and zero-length identities
change the model.

```mermaid
flowchart LR
  subgraph full["Exact offline comparison"]
    T[Complete tapes] --> F[Pair staircases] --> C[Minimum cut]
  end
  subgraph prefix["Observed evidence"]
    P[Delivered prefixes] --> L[Group marks by depth]
    L --> D[Price opposite arrivals and list ends]
    D --> B[Match remaining token capacity]
    B --> V[Lower bound]
  end
```

## A decomposition at the observed cut

Write $p_i$ for the exposed length of row $i$, $q_j$ for the
length of column $j$ and $x_i,y_j$ for lengths in **any** feasible
completion. The comparator may choose shorter prefixes than the
ones already observed. Define a price $0\le P_i\le p_i$ for
each row with the following property. Whenever $x_i<P_i$, at
least $P_i-x_i$ units can be assigned to reverse events strictly
after the observed cuts $q_j$. Each such event may receive at
most one unit over all rows. Compute symmetric prices $Q_j$.

For the row side this implies

$$
 \sum_i P_i\le
 \sum_i\min(x_i,p_i)+\sum_j(y_j-q_j)_+ .
$$

The right side is integral. Round up the left side, repeat
in the other orientation, and add. The two right sides sum
to the comparator's cost. Different feasible pricing rules may
be maximized **per orientation**. Picking the best rule separately
for each debtor can overload a single extension event.

### A charge for negatives

An exhausted row certifies a negative against every target it
did not reach. If shortened at all, it cannot exhaust. Those
columns must each exhaust in a feasible solution. A column with
$h_j$ pending origins at its observed cut still has at least
$h_j$ list ends to buy, one per pending origin. Split each such
event equally among all exhausted rows missing that target.
Equivalently, with $b_j$ such rows, refund $h_j/b_j$ per negative
debtor. Omit a column with no debtors. A nonexhausted row takes
no negative refund. Write $N_i$ for this price.

The computation needs no list of missing pairs. Count terminal
rows and subtract, per target, the terminal rows whose arrivals
contain it. To price a row start with the sum of column refunds
and subtract the ones for reached targets. Returns to the row's
own root count here only if delivered by a positive path.

### A charge for positives

For a row with $p_i>0$, examine its cut at $p_i-1$. A **mark**
is its root at time zero or a distinct first arrival up to that
cut. Let $D_i$ be the distance of the origin at the head of the
BFS queue there. Earlier events determine this origin and every
mark's distance. Group marks by distance, folding all distances
at least $D_i$ into the final band $D_i$. Every outgoing list
from a smaller distance has already ended. All neighbors of a
vertex in band $l<D_i$ therefore occur among the marks and
have band at most $l+1$. This is the only breadth-first property
used in the charge.

Assign a share $c_{iv}$ to each mark $v$ such that
$\sum_i c_{iv}\le1$ for each vertex. Let $a_{iv}$ be its age,
the number of events through its first discovery. The root's
age stays zero. Two choices are compared.

* **Equal** splits equally among the rows marking $v$.
* **Proportional** splits in proportion to $p_i-a_{iv}$.

Write $g_l$ for the minimum share in band $l$ of this row.
Omit the row index below. Let $U_j$ contain the column root and
all its arrivals through $q_j$. Suppose a shortened row $x<p$
has reached band $r$, the greatest band of a mark of age at
most $x$. Fix a positive column such that $U_j$ misses every
mark through band $l\ge r$.

**Layer lemma.** Its reverse extension must contain a new arrival
in band $l$. If $l\ge r+2$ it also needs a new end event for an
origin in that band discovered after $q_j$.

**Proof.** A direct forward proof would put the column root in
a marked band through $r$. The remaining possibilities are a
reverse hit on the row root or a meeting at one of its already
reached marks. Follow the reverse search's discovery path from
the column root to such a mark. It starts outside the first
$l+1$ bands and ends at band at most $r$. Reading the path in
the forward direction, no step from a band below $l$ can
increase the band by more than one or leave the marked set.
Consequently the path meets band $l$, including in the case of
a folded last band. Every such vertex is new to the column by
hypothesis. When $l\ge r+2$, at least two more reverse steps
follow that vertex en route to the chosen mark. Its list must
have ended before its successor could be expanded. ∎

The same mark may be used by several row proofs on this column.
Each arrival is charged once per debtor at most, with charge
bounded by that mark's share. Distinct bands of one row use
distinct vertices. The same argument applies to end events of
new origins, whose tokens are separate from arrival tokens and
from the old pending ends used for negatives.

### Evaluating every possible shortened cut

Let $f(v)$ count columns with $v\in U_j$. A positive count lower
bound $K$ is the maximum of the following observed quantities.

1. The number of target roots actually reached by the row.
2. The number of reverse roles actually reaching the row root.
3. The largest $f(v)$ over the row's genuine arrivals.

Take the empty maximum to be zero. A root by itself is not a
positive proof. The third rule includes either a forward direct
hit or an interior meeting for every counted column.

For each cut $x<p$ put

$$
  M(x)=\left(K-\sum_{a_v\le x}f(v)\right)_+,\qquad
  u(x)=\min_{a_v\le x} c_v .
$$

Let $M_l$ use all marks through band $l$ in place of the cut in
this formula. These are union bounds on missing positive columns.
At least $M(x)$ positive columns need a new arrival among the
cut's marks. Those avoiding the entire band prefix through $r$
have a second guarantee, an arrival in band $r$. Charge the
better guaranteed share to each such column. A safe total is

$$
  J(x)=M(x)u(x)+M_r(g_r-u(x))_+ .
$$

This uses the nested sets of actual missing columns. It does
not assume that subtracting their lower bounds gives a lower
bound on the difference of the sets.

For each possible $x$, the following are successively stronger
guarantees on the total available from extension events.

$$
\begin{aligned}
  L(x)&=N+J(x)+\sum_{l>r}M_l g_l,\\
  T(x)&=L(x)+\sum_{l\ge r+2}M_l g_l .
\end{aligned}
$$

The first sum counts arrivals. The second counts ends of newly
discovered origins. An optional variant reserves one pending
list end from each nonempty pending queue. Split this reserved
unit equally across **all** $m$ rows. Each relevant negative
debtor can use $1/m$ in addition to its equal share of the
remaining $h_j-1$ ends. A positive missing through band $r+1$
must discover a new vertex and then expand it before reaching
the proof mark. It must therefore have ended at least the
current old list. Add $M_{r+1}/m$ with that modified negative
refund, interpreting a nonexistent band as zero. A row cannot
make both a positive and a negative claim on the same column.

Given any such guarantee $G$, the price is

$$
   P=\min\left(p,\ \min_{0\le x<p}\{x+G(x)\}\right).
$$

Use zero if $p=0$. This proves the extension property at every
comparator cut. For the **single** ablation take
$G(x)=N+M(x)u(x)$, omitting the layer lemma. Between successive
first marks the guarantee is constant, so inspect only the root
and first discovery ages. Prefix minima, union counts and two
suffix sums suffice.

## Packing the unused intervals

A completion paying more than its price within the observed
prefix has some capacity left. For each row, consider token
positions in $(P_i,p_i]$. The token of integer ordinal $k$ has
the weight of this interval's intersection with $(k-1,k]$.
Give the reverse tokens the analogous weights from $(Q_j,q_j]$.

Join a forward token $(i,k)$ to a reverse token $(j,l)$ if the
cell is still unresolved at $(k-1,l-1)$. A feasible solution
must buy one of the two tokens in full. In particular any
fractional matching on these token weights adds its value to
$\sum_iP_i+\sum_jQ_j$ as a lower bound. To see this, charge each
matched weight to a bought endpoint. All such charges on role
$i$ use at most $(\min(x_i,p_i)-P_i)_+$ in addition to its base
price. If $x_i<P_i$ its base deficit was paid by opposite events
**outside** the token intervals. The two charges cannot collide.

The implicit matching spreads a token pair's weight product
divided by the larger total weight of the two shores over
each eligible pair. With either shore empty use zero. This
respects all token capacities. We only need a lower bound on
its value.

* Mark $v$ of age $a$ is visible on all residual tokens of
  this role above $a$, hence with mass
  $(p_i-\max(a,P_i))_+$. Count just once per role. Separately
  count the mass seeing the root seed before any genuine return.
* Neither endpoint can have exhausted before these token
  thresholds. An earlier proof needs a common visible mark,
  allowing either root as an endpoint but excluding the case
  of two bare seeds. For each forward token, subtract the sum
  of matching reverse masses from the total reverse mass and
  clip below at zero. For a bare seed subtract only genuine
  arrival mass. This bounds the eligible reverse mass below.
* Integrate over the forward token intervals, changing sums
  only at a first arrival, including the first return. Repeat
  with the shores exchanged and use the larger bound on that
  same matching. **Packing only** sets the base prices to zero.

The implementation uses the best total layered prices within
each orientation before packing, breaking ties deterministically.
It also retains the two independent orientation roundings and
packing-only result as separate bounds, taking the maximum.
There is no double rounding of a fractional price plus a
matching. All shares are rounded down to multiples of $2^{-64}$
before use. Integer arithmetic is exact in the reference and
the final lower bound rounds up because paid events are integral.

For $E$ delivered events and $m,n$ roles, the
[calculator](../bench/vldb/crj/rectangle_proof/layer_price.py)
needs expected $O(m+n+E)$ dictionary operations and linear
auxiliary words, counting fixed many arithmetic operations per
mark or band. The claim assumes constant-cost word operations
with enough bits for the products. The Python implementation
uses arbitrary precision and stores explicit prefixes. It neither
visits all $mn$ pairs nor reads any unseen adjacency. It assumes
authentic BFS prefixes and is not a verifier for forged traces.

## When the certificate is exact

Use the [private chains](crj-rectangle-proof.md) with $d\ge1$
private internal vertices per half-path and hub $h$. In the
matching-first order every diagonal meets at $h$ at depth
$p=2d+1$ events on each tape. The retained marks through $p-1$
are private on each axis and absent from the other. The final
arrival certifies $K=n$ positives for every role. All shares
are one. At the seed, the layer price is at least $n(d+1)$.
A cut reaching band $r\ge1$ costs at least

$$
   2r-1+n(d-r+1).
$$

Both expressions are at least $2d+1$ for $n\ge2$. Therefore
every role is priced in full. The matching costs $(4d+2)n$,
certifies every cell and proves exact optimality without
examining unseen neighbors. The argument applies to every
ordered graph consistent with those prefixes.

**Width one is different.** Now the reserved-end variant
certifies $2d$ on each side. At band $r<d$ it counts $d-r+1$
arrivals, $d-r-1$ new-origin ends and one old list end. At
band $d$ the last pre-hub arrival and one extension already
sum to $2d$. The last residual tokens form a unit matching,
giving $4d+1$.

To attain this lower bound, order the hub before all other IDs.
Let $x,y$ denote its adjacent private vertices on the source
and target sides. Take two fresh IDs $a,b$. Add $x\to b$ and
$a\to y$. Both diagonal prefixes remain unchanged. The unique
source-target path still has length $2d+2$, so the optimum
is $4d+2$. Exchange the two new destinations to obtain
$x\to y$ and $a\to b$. Every degree and both purchased tapes
stay unchanged. At forward depth $p+1$ the next edge reaches
$y$, already present in reverse at $p-2$. Their sum $4d+1$
meets the certificate. No valid lower bound from these observed
prefixes and degree arrays alone could certify $4d+2$ on the
first graph.

## Evidence and limits

[Prefix tests](../bench/results/crj-rectangle-proof/layer-checks.json)
check all 13,747 cuts on every nonempty rectangular factor choice
on all 16 two-node directed graphs. Full prefix-vector enumeration
independently checks each exact min-cut optimum there. The larger
checks sample cuts, including mixed signs, cycles, loops,
overlapping endpoints and zero prefixes. They use all 512
three-node graph masks and 2,000 seeded draws on four nodes.
Nineteen width-one pairs of graphs separately verify the
degree-preserving shortcut and the adjacent optimum values.

| IDs | Products | Cuts | Layers beat single | Ends beat layers | Combined exact |
|---:|---:|---:|---:|---:|---:|
| 2 | 144 | 13,747 | 0 | 0 | 1,988 |
| 3 | 914 | 10,968 | 26 | 13 | 1,292 |
| 4 | 3,773 | 18,865 | 141 | 48 | 976 |

No prefix bound exceeded the exact comparator. Many arbitrary
cuts reveal too little to match it. In particular a zero exposure
gives price zero on positive-cost products. Union bounds lose
power when several marks repeatedly certify the same opposite
roles. Equal prices sometimes beat proportional ones and sometimes
lose. On a completed paired run the number of paid rounds is an
independent lower bound and can exceed the new calculation.
Always retain that alternative.

The use of a bipartite packing to lower-bound required paired
work has clear antecedents. [Chen et al.](https://www.ijcai.org/Proceedings/2017/69)
give a vertex-cover bound for front-to-end bidirectional heuristic
search and a factor-two expansion guarantee.
[Shaham et al., Definition 7](https://sites.ualberta.ca/~nathanst/papers/shaham2017min.pdf#page=5)
cluster search states and use a weighted cover.
[Shperberg et al., /tmp/tl-vldb12/crj-eviction/bench/vldb/crj/rectangle_proof/5](https://cdn.aaai.org/ojs/4078/4078-13-7135-1-10-20190704.pdf#page=5)
study a dynamic cover of frontier states.
[Haeupler et al.](https://arxiv.org/pdf/2410.14638#page=13)
study instance-optimal edge-query complexity for bidirectional
shortest-path search, including a hidden two-edge replacement.
[Požar](https://arxiv.org/abs/2608.26952) considers local discovery
on positive-weight simple graphs with fixed adjacency order and
degree access. The result here is narrower. It combines
observed layer crossings, paid list ends, and residual fractional
matching for a product of retained role tapes. It does not compare
against arbitrary correct graph algorithms. No priority claim is
made for matching, vertex-cover duality or BFS layer arguments
individually.

### Schedule ablation

The [controlled panel](../bench/results/crj-rectangle-proof/center-panel.json)
runs all seven [orders](crj-paired-guard.md) on 17 shapes at
widths 12, 48 and 192. It includes shared and private labels,
shortened paths, multiple witnesses, missing paths, unequal
dimensions and the four [owner-history](crj-owner-history.md)
counterexamples. Each transpose repeats the original run for
verification. Count each input only once in the table. Independent
closure verifies the weighted result, and every width-12 input
also receives a full staircase cut. Wider cases use the proved
shape prices. The sum of the 51 optima is 54,675.

| Order | Events | Calls | Lower than Probe | Higher | At OPT | Bound exact |
|---|---:|---:|---:|---:|---:|---:|
| Row | 108,306 | 668,556 | 0 | 48 | 0 | 26 |
| Probe | 100,684 | 668,556 | 0 | 0 | 0 | 26 |
| Match | 57,700 | 668,556 | 45 | 0 | 21 | 36 |
| Center | 57,700 | 139,837 | 45 | 0 | 21 | 36 |
| Pilot | 63,780 | 353,154 | 33 | 3 | 18 | 29 |
| Capped | 64,104 | 353,250 | 30 | 0 | 18 | 29 |
| Guarded | 99,462 | 389,722 | 30 | 0 | 0 | 27 |

Match isolates order. Center further omits 528,719 known
demands at the same physical price. The pilot regresses on
Evict at all three sizes. Calls include nine interrupted
speculations for Capped and 33 for Guarded. The quarter
allowance recovers little of the possible event reduction,
despite a substantial call reduction. These graph families
favor interior meetings. The exhaustive tiny panel and the
adversarial examples in the scheduling study show losses for
unrestricted Match and Center. No general speedup follows.

The [wide case](../bench/results/crj-rectangle-proof/center-wide.json)
runs Capped on 32,768 roles per shore with two private internal
vertices per half-path. This is 196,608 graph edges and
1,073,741,824 **distinct demands**. It is not a billion-edge
graph. Weights $1+(i\bmod3)$ and $1+(j\bmod5)$ give
6,442,156,035 solutions. The matching visits 32,768 cells,
then omits 1,073,709,056 without a residual scan. The observed
327,680 events equal both the closed form and the calculated
prefix bound. Here even the single-mark bound suffices because
width greatly exceeds path depth. The 589,814-event Probe entry
comes from the chain identity, without executing a billion
ordinary calls.

These runs measure Python reference operation counts. They do
not compare HTTP or embedded latency. A full matching may need
to keep many more simultaneous row prefixes than a row-window
sweep. Retention pressure, charged proof bookkeeping and failed
attempts are relevant even when the event bound is excellent.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
python3 -B -m "$proof.layer_checks" | cmp - "$out/layer-checks.json"
python3 -B -m "$proof.center_checks" | cmp - "$out/center-checks.json"
python3 -B -m "$proof.center_panel" | cmp - "$out/center-panel.json"
python3 -B -m "$proof.center_panel" --wide | cmp - "$out/center-wide.json"
```
