# A hard posting budget for one deterministic CRJ plan

```sh
python3 -B -m unittest bench.vldb.crj.hard_budget.test_budget
python3 -B -m bench.vldb.crj.hard_budget
```

These offline checks reuse the [posting cut](../postings/cut.py) over
fixed BFS tapes. Run from the repository root. No store, query text,
timings, worker changes or private receipts enter either command.
Use the [finite transcript adapter](TAPE.md) for a separate private replay.

## What is capped

Fix role, graph, predicate, neighbor order, and the paired or compatible
meeting certificate rules [used by the oracle](../../../../docs/crj-posting-oracle.md).
An arrival or a list end costs one delivery. Each root retains its own
prefix. E is their total length. U is the number of distinct cells
`(role, vertex, previous_neighbor)` used by those prefixes. The initial
position in each list has previous neighbor `None`. Every cell remains
available for the whole batch. Sharing saves reads, never deliveries.

`choose.choose(streams, certificates, cap=K)` brackets the minimum E
subject to U ≤ K. The returned upper plan always obeys K. A return of
`None` means K is below the exact cell minimum. Omitting K instead
brackets the smallest deterministic ratio max(E/e, U/u), where e and
u are the separate minima. This is the worst multiplicative ratio over
all nonzero nonnegative prices. The two pure prices attain the two
terms and every weighted optimum costs at least the same weighting
of e and u. The all-free ratio is undefined.

Both tasks assume finite complete profiles, known clauses and arbitrary
offline prefix selection. Keep a stream entry for every role-root, even
if its tape is empty. Live worker order, replay, other roots' verdicts,
closed-frontier shortcuts, edge-only charging and physical cache hits
are outside these claims. K bounds distinct logical cells in a pinned
inventory. Search state, the cut network, peak memory and time require
separate measurements.

The mathematical model permits arbitrary finite integer counts.
The executable inherits the posting cut's unsigned 64-bit price and
capacity limits, including the sum used for its implication capacity.
A rejected price or capacity raises an exception. It supplies no
infeasibility certificate.

## A feasible point between two quoted plans

For positive integers a,b one scalar cut minimizes aU+bE. Start with
an event minimizer on the high-U side and a cell minimizer on the low-U
side. The target is U=K or E/e=U/u. Check endpoint optima first.
At the price tying the two endpoints, a strictly cheaper plan replaces
the endpoint on its own side. The new chord crosses the target strictly
lower. Finitely many cost pairs and exact fractions suffice. A proposal
exactly on target meets its lower bound. Tied pure prices can expose an
event minimizer already within K, handled before querying another slope.

When the endpoints tie at the exact optimum C, the lower bounds are

* (C−aK)/b events at the hard cap
* C/(au+be) for the deterministic ratio.

The corresponding fractional choices attain both bounds in expectation.
A single draw can exceed a hard cap. We construct a deterministic path
between the plans on the same supporting line.

1. Keep Boolean switches only for deliveries and cells bought by exactly
   one endpoint. A switch deletes an old purchase or adds a new one.
   Group consecutive changed deliveries of a root into blocks ending at
   the clause thresholds that change and at the longer prefix. Growing
   needs earlier blocks. Dropping needs later blocks. A new delivery
   requires its new cell and deleting a cell requires dropping all its
   deliveries.
2. Each staircase clause is a disjunction of two prefix thresholds. If
   some literal holds at both endpoints, it holds along the whole path.
   Otherwise exactly one literal disappears and one appears. Require
   the replacement before losing the old threshold. These implications
   give valid prefixes and certificates for every outgoing-closed set
   of switches.
3. Give each switch its signed scalar cost. Connect the source to savings
   and charges to the sink at their absolute weights. The two totals
   agree at S. Implication capacities are S+1. A cut obeying them costs
   S plus the net change of its source-side switches. A cost below S
   would improve the original optimum. Unswitched cells can overcount
   if all their users vanish, which would only strengthen this
   contradiction. Thus the minimum is S, all terminal arcs saturate
   and no scalar-optimal prefix can carry an unused cell at positive a.
4. Drop the terminals. Switch strong components of the residual network
   one by one, sinks first. Every initial segment is outgoing-closed in
   the residual, hence an optimum cut. The endpoints are the empty and
   full segments. Each step preserves C, but its direction along the
   line can vary. Recheck the selected allocation against the original
   clauses, tape lengths, cell union and support price.

With H changed threshold blocks, D changed cells and L replaced clauses,
the auxiliary flow uses H+D+2 vertices. Its arcs are linear in H+D+L
plus occurrences of changed cells in changed prefixes. Scanning each
full purchased prefix and retaining both endpoint inventories costs
additional work and memory. The construction avoids enumerating the
full family of tied cuts.

### A measurable deterministic error bound

Take the first step crossing the target. Write X for its increase in E
and Y for its decrease in U. Both are positive and bX=aY. At a hard cap
the previous point used at least K+1 cells. Its successor uses at least
K+1−Y. Thus the feasible answer costs at most a(Y−1)/b events above the
lower bound. Rounding that lower bound up is also valid for integer E.

At the normalized diagonal write t in [0,1] for the fractional crossing
position. The adjacent endpoints overpay by tY/u and (1−t)X/e. The
smaller excess is at most XY/(Xu+Ye), attained in the continuous bound
where those quantities agree. Scoring the entire path can only help.
The result reports the supporting price, the crossing (X,Y) and this
additive bound, even when the walk misses the true deterministic optimum.

### Charging both retained pools

Pass `cap=Retention(K, d, c)` to require dE+cU ≤ K, for fixed integer
charges d ≥ 0 and c > 0. One increment of a root costs d private units
even on a cache hit. The first purchase of an oriented cell costs c
additional units. In this arena model the allocated prefixes can be
built monotonically from zero. Every intermediate state fits if the
final one fits. This applies separately to each proposed allocation.
The cut walk itself is an offline computation and does not keep all
its intermediate plans within K.

Write P=dE+cU. Start from a P-minimizer instead of a U-minimizer on
the feasible side. At a positive slope n/m optimize mE+nP, so the
existing scalar prices are a=nc and b=m+nd. The event lower bound is
(C−nK)/m. The crossing reduces P by cY−dX, so the additive guarantee
is n(cY−dX−1)/m. For the four-cycle below with d=1, c=4 and K=79,
the only undominated costs in (E,P) order are (32,64) and (16,80).
The predicted 15-event gap is attained, from 17 to 32. A real engine
must account separately for buffers, fixed state, visited sets,
growth, replay and every other live allocation. The arithmetic is
conditional on the fixed-width representation.

### A relative guarantee from the two adjacent prefixes

At the normalized crossing let s and r be the two measured E/U ratios
before and after switching. Put t=e/u. Then 1 ≤ s < t ≤ r. If the
larger normalized cost at each endpoint is A or B respectively, the
two normalized vectors are

```text
(αA, A) and (B, βB), where α=s/t and β=t/r.
```

Let D=min(A,B). Replacing both A and B by D can only reduce a mixture's
cost. The best mixture of these two cheaper vectors has equal normalized
coordinates D(1−αβ)/(2−α−β), by linear interpolation. The crossing
lottery for the actual vectors achieves the supporting lower bound ρ.
The returned deterministic score is therefore at most

```text
 D ≤ ρ (2−α−β)/(1−αβ) ≤ ρ 2√(r/s)/(1+√(r/s)).
```

The second inequality uses α+β ≥ 2√(αβ). The reported `factor` uses the
first expression with exact fractions. If each cell occurs at most R
times across all roots, r/s ≤ R. In particular 2√R/(1+√R) is a uniform
approximation factor against the lottery and hence also against the
best deterministic plan. Without a crossing the returned objective is
already exact. When every cell is private E=U throughout.

This is an offline rounding guarantee. Online policies lack the full
prefixes and a given policy can do worse. Nor does it bound either
absolute cost by this factor times its own pure minimum. The comparator
itself pays for the tradeoff.

### All three bounds can be attained on the same graph

Four sources form a directed four-cycle. Four targets have respectively
1, 1, 2 and 2 private incoming leaves. Demand all 16 source-target
pairs. All are negative. A certificate allocation must exhaust all
four sources or all four targets, otherwise the omitted endpoints have
an unresolved pair. Exhausting all sources requires four copies of the
same eight cells in different BFS orders. Exhausting all targets costs
3+3+5+5 private events. Thus the only undominated points are (32,8)
and (16,16), both minimizing E+2U at 48.

At K=15, 18 events is the fractional lower bound and 32 is required,
giving the full 14-event additive gap. The best lottery at unknown
prices mixes the two plans equally for a ratio of 3/2. Each deterministic
endpoint costs 2 on the normalized scale. The additive excess is 1/2
and the multiplier is 4/3, exactly the uniform bound for R=4.
For a fixed price chosen independently of the draw, compare the
expected cost to the optimum at that price. Taking the worst price
after observing each draw would instead give 2 for both outcomes.

The factor is asymptotically tight for each fixed integer R ≥ 2.
Replace the four-cycle by an R-cycle with a long path leading out.
Each forward root still exhausts the same H cells. Take R private
reverse roots, each with a number of leaves making its exhaustion
length within one of H/√R. With all cross demands the only undominated
points approach (RH,H) and (H√R,H√R) up to bounded rounding error.
Their normalized vectors approach (√R,1) and (1,√R).

### Why this does not admit requests online

Take one negative demand from s to t and two disjoint directed paths.
One starts at s and one ends at t. Both initially have ℓ ≥ 1 edges.
In one graph extend the s path at the far end by ℓ+1 edges. In the other
extend the t path by the same amount using the same fresh vertices.
The two endpoint degrees, total sizes and first L−1 deliveries in each
role agree, where L=2ℓ+1. The short exhaustion costs L and the long
one costs 2L+1. All cells are private, so offline achieves E=U=L.

Require a prefix certificate even if the policy knows this family of
negative instances. Assume it can observe only the two event streams.
Whichever orientation first reaches its L-th event can be the long
one. It has then paid L on that side and must pay L on the other side
or finish the longer path. The paired policy attains 2L. For any cap
from L through 2L−1, a randomized policy's worst-case success is at most
one half by averaging over the two graphs. Choosing an orientation
uniformly and switching after L if necessary achieves expected work
3L/2 on this known two-instance family. This is tight by the same
averaging argument. Other metadata or proof rules can separate the
graphs earlier. See also the [first-hit analysis](../../../../docs/crj-shared-price.md).

## Exact joint budgets are hard on one-hop graphs

Consider [CLIQUE](https://doi.org/10.1007/978-1-4684-2001-2_9) on a
simple undirected graph G with n vertices, 6 ≤ k ≤ n. Smaller k and
out-of-range inputs can be handled in polynomial time. Use a fresh
source and target per vertex, with a negative plus demand between them.
For every undirected edge ij create a distinct sink with incoming p
edges from sources i and j. Give each source additional private sinks
up to degree d ≥ max(1, maximum degree). Give every target d−1 private
predecessors. No other p edges exist. The resulting directed graph has
no walk longer than one edge. Isolated endpoints can occur under a
different predicate.

For two sources and one common sink z, the actual forward tape at each
source s contains these three cells.

| Key | Answer | Distinct uses per root |
| --- | --- | ---: |
| (f,s,None) | z | 1 |
| (f,s,z) | end | 1 |
| (f,z,None) | end | 1 |

The first two keys differ by s. Only the last key is shared. Together
the roots use six deliveries and five cells. More generally each forward
exhaustion costs d neighbors, one root end and d sink ends. Reverse
exhaustions cost 2d−1 private events each. No cell occurs at more than
two roots. Both proof models require an exhaustion for each pair. Extra
work can only increase either coordinate, so select exactly one direction
per pair. For forward subset T of size m the costs are exactly

```text
B = n(2d−1)
E = B + 2m
U = E − number of edges induced by T.
```

For the reduction take d=n−1 so both budgets are nonnegative. Require
E ≤ B+2k and U ≤ B+2k−binom(k,2). Then m ≤ k. On [0,k−1],
the concave function 2m−binom(m,2) is minimized at an endpoint. Both
values exceed its value at k for k ≥ 6. Thus m=k and every possible
edge must be present. Conversely a clique meets both budgets. The
construction is polynomial with d ≤ n. Prefix lengths are polynomial
witnesses, giving NP-completeness even with unary budgets, disjoint
negative pairs and at most two uses per cell.

The reduction also handles a simultaneous cap on E and P=d′E+c′U
for any fixed nonnegative d′ and positive c′. Use the same event cap
and require P ≤ (d′+c′)(B+2k)−c′binom(k,2). The concavity argument
uses 2(d′+c′)m−c′binom(m,2) and k > 1+4(d′+c′)/c′. Excluding any
fixed number of small k retains hardness.

### Normalizing by the two separate minima is hard too

The previous decision thresholds need not correspond to the same ratio.
The following padding forces that alignment with integer rounding. First
pad G with isolated vertices until r=n−k is even and at least 30. Write
m₀ for the resulting edge count. Add h=100n² universal vertices forming
a clique and adjacent to all old vertices. The new target q=h+k is
attainable exactly when k was attainable in G. Define

```text
N = h+n                  M = binom(h,2) + hn + m₀
p = r+2                  d = N−1
L = binom(q,2)           δ = M−pN
Δ = L−δ = 2h + pn − m₀ + binom(k,2)
B = ceil(pqδ/Δ).
```

Use the same construction with d−p/2 private predecessors per target,
so choosing forward now adds p events. Append B−N(2d+1−p) fresh
negative demands each costing one private end on either side. Their
endpoints can occur only under another predicate. The count is
nonnegative and polynomial. Indeed 0 < Δ ≤ 3h and δ ≥ h²/3 by the
choice of h. Hence B ≥ 32h²/9 > 2N² and B > Δ.

Here e=B and u=B−δ. To see the latter, maximize induced edges minus p
per chosen vertex. For any fixed subset of old vertices, the gain as a
function of the universal count is convex and larger at h than at zero.
With all h present every additional old vertex increases the gain.

Use the decision ratio (B+pq)/B. Its event budget is B+pq. Its cell
budget rounded down is B+pq−L, since Δ−1 < pqδ/B ≤ Δ by the ceiling
and B > Δ. The same concavity argument with p in place of 2 forces
exactly q forward choices forming a clique, because q > 2p+1.
Conversely the clique meets both thresholds. The two separate minima
are computable by scalar cuts. This proves NP-completeness for the
normalized deterministic decision as well. The large padding serves only
as a polynomial reduction.

## Small checks and limits

For G equal to the complete graph on eight vertices with d=7, choosing
m forward roots gives E=104+2m and U=E−binom(m,2). The minimum of
3E+4U is 728 at m=0 and m=8 alone. For K=101 the supporting lower
bound is 108 events. The exact deterministic optimum is 116 at m=6.
The scalar walk returns 120 in one component. The deterministic
normalized optimum is 29/26 at m=6. The walk returns 26/23 with lower
bound 91/85 and additive guarantee 6/85. This is a failure of exact
recovery even though the scalar cuts are exact.

Connect two such groups by one more negative demand from a first-group
source to a second-group target. The two whole-group switches now have
a required order. The first group can turn forward alone. At K=196
that intermediate point takes 224 events, meeting the lower bound
exactly. The all-forward endpoint would use 240. The same test chains
nine groups and verifies each intermediate allocation.

## Prior work and scope

The scalar reduction, residual characterization of minimum cuts and
general multi-budget cut hardness have precedents. See
[Picard and Queyranne](https://doi.org/10.1007/BFb0120902),
[Multi-budgeted directed cuts](https://doi.org/10.1007/s00453-019-00609-1)
and [binary bicriteria cuts](https://doi.org/10.1002/net.70023).
[Byun and Dimitrakopoulos](https://www.gerad.ca/en/papers/G-2013-60)
study closure with a global capacity constraint and use parametric flow
for its LP relaxation. Hardness after imposing one budget and the use
of scalar prices for a fractional solution are established ideas.

[Mastin, Jaillet and Chin](https://arxiv.org/abs/1401.7043) analyze
pure and mixed strategies for minmax regret. Our lottery likewise makes
the distribution visible before price selection and keeps its realized
draw hidden. We divide cost by each price's optimum. In the two pure
scenarios scaled to E/e and U/u, both optima are one. Subtracting one
from our ratio gives exactly additive regret on those normalized
scenarios. Additive regret in raw events or cells would use different
units and scaling. Our multiplicative comparison uses the ratio itself.

The checks here address simultaneous charges realized by retained
reachability prefixes, including the one-hop logical end cells. They
establish neither priority for the general methods nor a competitive
bound on executor time.
