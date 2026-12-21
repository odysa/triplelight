# Competitive reachability with shared posting costs

A source factor may prove several outgoing edges for a binding.
Each verified $s\to a$ makes a retained search from $a$ useful for
all such sources. The [rectangle analysis](crj-witness-overlap.md)
prices ordinary private cursors. Here one payment can advance
several cursors, including a shared continuation. We compare two
offline optima under exactly the same physical charges.

**Result.** Suppose each demanded source has at most $d\ge1$ known
anchors. The total number of anchors is unrestricted. Write $\rho$
for the ratio to ordinary forward and reverse searches with the
known edge facts, and $\sigma$ for the ratio when continuations
are also available. The attainable simultaneous worst-case region is

$$
\sigma\ge d+2,\qquad \frac2\rho + \frac d\sigma \le 1.
$$

The upper bound is deterministic. The lower bound applies also to
expected work of always-correct randomized algorithms against fixed
inputs. It holds even with all in- and out-degrees known. These are
sequential posting charges with retained state. The result makes
no claim about time, random seeks, memory caps or actual compressed
page fetches.

```mermaid
flowchart LR
  subgraph Before
    P[Unresolved pair] --> L[Advance private tapes in lockstep]
    L --> U[Count distinct postings afterward]
  end
  subgraph After
    K[Source facts] --> Z[Eligible continuation frontiers]
    R[Unresolved pair] --> F[Two ordinary frontiers]
    Z --> D[Replay retained postings]
    F --> D
    D --> C[One account per missing physical key]
    C --> A[Buy first saturated keys]
    A --> D
    D --> V[Decide from the delivered prefixes]
  end
```

## The model

Use one graph, one predicate and one query direction, possibly the
inverse of storage order. Each ordinary role has a deterministic
forward tape $F_s$ or reverse tape $R_t$. Known facts give a set
$A_s$ of direct successors of $s$. Optionally one forward tape $Z_a$
per distinct $a$ can contribute to all pairs with $a\in A_s$.
A new demand can be chosen in any order. Assigning a price to a
specific demand order does not require materializing the product.

An event is a neighbor or a list end, including an empty list. Its
physical key is the direction, expanded vertex and previous
neighbor, with a special start token. A fixed snapshot and fixed
deterministic ordering give the same value for a given key. The
price $p_k>0$ must be known before revealing that value. Pay once
for each distinct key in the union. The key of a suspended cursor's
next event is observable, its unseen value is hidden. The exact
test harness uses ordered BFS with ascending IDs. It represents
tapes as complete tables so it can independently check them. The
scheduler's choices use only already delivered values and the next
keys. Opposite directions have distinct keys. Two forward roles
at the same vertex can have identical tapes.

An ordinary arrival at the opposite endpoint, ordinary exhaustion,
or an allowed positive interior meeting decides a pair. A reverse
arrival at any $a\in A_s$, or an arrival at $t$ on $Z_a$ for such
an $a$, proves a positive. Known $t\in A_s$ is free. Existing
free identity rules for `*` apply on active graph terms, and `+`
requires a nonempty path, including on a diagonal. A continuation
miss never proves a negative. We take no further closure of the
supplied facts or reached sets across demands. Computing that
closure or permitting arbitrary extra inferences changes the
comparator. Each positive pair contributes the product of its
endpoint masses once, regardless of the number of certificates.
The experiments here check individual signs and retain repeated
endpoint pairs. They do not measure a native weighted aggregate.

An offline witness assigns a prefix to each permitted role. Let
$O$ be the union of ordinary keys and $Z$ the union of continuation
keys. Its price is $p(O\setminus Z)+p(Z)$, where $p$ sums key
prices. The ordinary optimum $\mathrm{OPT}_0$ requires zero
continuation lengths, while $\mathrm{OPT}_*$ minimizes over all
permitted lengths. Both allow known edge credit. No advantage in
ordering or seeking is given to the comparator.

## Why pricing a logical schedule afterward fails

Take $n$ distinct sources, each with edges to $A$ and $B$. Let $A$
have no outgoing edges. From $B$ start a chain of $L$ edges. Use a
single target $t$ on a disjoint component with a reverse chain of
$n(2L+5)$ edges ending at $t$. Add $t\to D$ for the other factor.
The factors `?s p A` and `?t p D` select exactly these bindings.
Every path demand is negative.

An ordinary forward cursor exhausts in $2L+5$ deliveries. The
distinct forward union costs only $3n+2L+2$, counting three
source-specific postings per row, the empty $A$ list and $2L+1$
chain postings. This is optimal since every negative demands
forward or reverse exhaustion and reverse exhaustion costs more.
The extra continuation is useless for negativity. A logical
pairing schedule buys a new reverse event on every paired round,
even when the forward side repeats a cached list. Its physical
cost is $3n+2L+2+n(2L+5)$. At $L=n$ the ratio diverges.

For $n=L=64$ the [exact check](../bench/results/crj-rectangle-proof/shared-obstruction.json)
found a union optimum of 322, a logical-pair replay costing 8,834
and two repaired schedules costing 643 each. Each repair still
replays 8,191 cached events. A smaller purchase count alone does
not remove CPU costs.

## Charging the pending physical keys

Choose $0<\lambda\le1$. On the current unresolved pair, include
the two ordinary roles and all eligible unfinished continuations.
Repeatedly deliver any retained next keys for free. Test for a
decision before spending more.

Give each physical key a nonnegative credit initially zero,
persistent across demands. While the pair is unresolved, raise
the credits of the distinct exposed misses. An ordinary frontier
has speed one and a continuation has speed $\lambda$. When roles
coincide, use the maximum speed on their common key. Stop raising
at the first price threshold, buy all newly saturated keys, and
deliver their values to the corresponding roles. A key is never
charged above its price. This version can pay several keys even
if one would have sufficed. Rate zero drops all continuations.

**Bound.** For every feasible assignment $(O,Z)$,

$$
 W \ \le\ (2+d\lambda)
 \left(p(O\setminus Z)+\frac{p(Z)}{\lambda}\right).
$$

At every instant of credit growth at least one of the current
roles is behind its comparator prefix. Otherwise the comparator's
certificate is already present. The next key of any such role is
an exposed miss after free replay and belongs to $O\cup Z$.
Outside $Z$ this supporting role must be ordinary, so the key's
speed is at least one. Inside $Z$ it is at least $\lambda$.
Consequently the elapsed credit time is at most the weighted
budget in parentheses, including any partial balances. Total
spending is at most total credit raised, at speed at most
$2+d\lambda$. This proof counts a shared key once even if a
different set of roles exposes it on a later pivot. No cursor's
prefix needs to be disjoint from any other one.

Taking the ordinary and augmented optima separately gives
$\rho=2+d\lambda$ and $\sigma=d+2/\lambda$. These attain the
entire lower boundary. In the ordinary-only problem $\lambda=0$
gives $2\mathrm{OPT}_0$. No finite augmented guarantee at this
rate follows. More generally, with positive role speeds, replace
$2+d\lambda$ by a bound on the total distinct-key speed in any
one step. In the witness sum use each key's price divided by the
minimum speed among comparator roles whose assigned prefixes
contain it.

The proof needs fixed prefix order, persistent key identity,
retained evidence and monotone decisions. It tolerates FIFO, a
different fixed fair traversal order with the same correctness
properties, arbitrary demand order, repeated endpoints and
concurrent use of the same tape by several roles. It does not
compare to a different traversal order or to random access. If
an earlier value can be evicted, neither free replay nor the
lifetime cap on charges is automatic.

This is a specialization of bounded-width covering. See
[Koufogiannakis and Young](https://arxiv.org/abs/0807.0644)
for a general greedy framework. The work here concerns the
physical identity of overlapping frontiers, simultaneous
comparators and the realizable graph lower bound. It does not
claim a new general covering algorithm.

### A one-anchor implementation without fractional accounts

For one common anchor, all unit prices and rate $\lambda$, drain
every available replay before each paid action. Number **paid**
ordinary pairs globally from one. Before pair $i$ bring paid
continuation purchases to $\lfloor\lambda i\rfloor$ unless the
cursor has already exhausted or the pivot is settled. If still
unresolved buy both ordinary misses. A free advance on the
continuation moves its position without increasing its paid
counter.

Whenever $\lfloor\lambda i\rfloor\ge |Z|$, the entire comparator
continuation prefix has been delivered by round $i$. One of the
ordinary misses must then belong to $O\setminus Z$. These charges
are distinct. Earlier paired rounds number at most $|Z|/\lambda$.
Writing $q$ for paid pairs gives
$q\le |O\setminus Z|+|Z|/\lambda$. If the last paid action was an
ordinary pair, total cost is at most $(2+\lambda)q$. If it was
continuation purchase $j$, then $\lambda q<j\le\lambda(q+1)$.
For $|Z|\ge j$, $2q+j\le(1+2/\lambda)|Z|$. Otherwise the pivot
at that purchase already had the complete comparator continuation
prefix. One ordinary miss in $O\setminus Z$ was still required.
Charge the extra round $q+1$ to this miss even though the pair was
never bought. This proves the same bound in the last case.

An optional initial prepayment based on a disjoint matching of $L$
nonfree demands remains valid when charging physical postings.
Each positive matched pair requires either a reverse root edge
or a forward edge entering its target, ordinary or shared.
Each negative needs an exhausted ordinary root list and therefore
its end token. These are disjoint across the matching. Thus
$L\le |O\cup Z|$, so frontloading at most $\lfloor\lambda L\rfloor$
shared payments respects the bound if $q<L$. At $q\ge L$ the
ordinary quota has caught up. The physical replay below tests
the version without frontloading.

## A degree-preserving lower bound

Use $d+2$ distinct tape roots, the forward source $s$, reverse
target $t$ and forward anchors $a_1,\ldots,a_d$. The outer patterns
`?s p a_i` for all $i$ and `?t p D` each have their designated
endpoint as the only binding. All anchors, endpoints and $D$ are
distinct. Retain the edges $s\to a_i$ and $t\to D$ throughout.

Give each forward root a private list of $M$ low-ID successors,
and $t$ a different list of $M$ low-ID predecessors. Give every
low slot a private high-ID replacement and a private reservoir
vertex. Each forward replacement initially has an incoming edge
from its reservoir. Each reverse replacement initially points to
its reservoir. Order all IDs in the following sequence.

1. All low vertices, disjoint by root and slot.
2. The target $t$, then all forward replacements.
3. The source $s$, anchors, and $D$.
4. The reverse replacements and then all reservoirs.

The base graph is negative. Hide an edge $u\to t$ where $u$ is
one of the forward roots. Choose a position $h<M$ on the selected
tape and position $M$ on the tape coupled to it. A forward root
is coupled to reverse $t$. When reverse $t$ itself is selected,
use $u=s$ and its forward tape for the backup.

For the two specified slots exchange the destinations of
$(u,\ell_f)$ and $(\ell_r,t)$, giving $(u,t)$ and
$(\ell_r,\ell_f)$. All remaining low slots of the selected list
must now contain larger IDs. For each forward replacement switch
$(u,\ell)$ and $(v,\mathrm{high})$ to $(u,\mathrm{high})$ and
$(v,\ell)$, using its reservoir $v$. For a reverse replacement
switch $(\ell,t)$ and $(\mathrm{high},v)$ to $(\ell,v)$ and
$(\mathrm{high},t)$. Private IDs prevent duplicates. Every
vertex keeps **both** degrees. The active domain, outer
bindings, predicate cardinality and all degree side information
are identical. No other root list has changed within its first
$M$ slots.

Before the chosen hit or its backup, these tapes have disjoint
low slots and expose the same history as the negative instance.
The first $M$ keys on each root list are distinct from those
on the others. There is no earlier interior meeting, cross-role
replay, exhaustion or credited reverse hit. With unit prices
the ordinary optimum for an ordinary hit is $h$ and for a shared
hit is $M$. The augmented optimum is $h$ either way. Transposing
the relation handles the opposite query direction, and reversing
the public ID order handles a descending list convention. One
source-target pair suffices, so ordering the demands cannot
evade this family. A point lookup, binary seek, direct jump to
the neighbor range around the target or other graph-dependent
side information can invalidate indistinguishability.

### Randomization and a finite first-hit criterion

Let each event on root list $i$ cost $w_i>0$ and choose finite
horizons $m_i$. Make $M>\max_i m_i$ large enough that
$M\min_i w_i>\sum_i w_i m_i$. Consider expected time to the
first hit on **positive alternatives** with depths $1\le h\le
m_i$. A schedule must also be correct on the negative instance.
We put no deadline on that negative or on graphs outside the
family in this finite claim. The elapsed time counts summed
charges. Simultaneous purchases can be linearized before seeing
their values.

For desired bounds $c_i w_i h$ with $c_i\ge1$, feasibility by a
randomized interleaving is equivalent to all inequalities

$$
 \sum_i c_i w_i^2 k_i(k_i+1)
 \ \ge\
 \left(\sum_i w_i k_i\right)^2+\sum_i w_i^2 k_i,
 \qquad 0\le k_i\le m_i,\quad k_i\in\mathbb Z.
$$

**Necessity.** Fix one random seed on which the algorithm is
correct throughout this finite family. Consider times to the
specified positions on the common negative run. Until a primary
position or its backup the observations are identical on the
corresponding positive run. Missing completion times can be
treated as infinite. Truncate at $\sum_i w_i m_i$, earlier than
any backup. For a prefix vector $k$, delete all other work and
place any omitted jobs at the end in tape order. This can only
decrease each selected truncated completion time. With
$D_k=\sum_i w_i k_i$ the resulting packed order has
$\sum w_i C_{ih}=(D_k^2+\sum_i w_i^2 k_i)/2$, counting each
cross product between two service intervals once. Taking
expectations proves the inequalities. The positive inputs are
fixed before the seed. There is no adaptive choice of an edge
after observing random actions.

**Sufficiency.** Write $b_{ih}=c_i w_i h$. The convex hull of
completion vectors of tape-respecting interleavings, plus the
nonnegative orthant, is a closed convex upper set. It contains
$b$ if for each nonnegative weight vector $\alpha$ some
interleaving has $\alpha\cdot C\le\alpha\cdot b$. This follows
by separation, since a separating lower support must be
nonnegative. We give such an order.

Within each tape pool adjacent blocks whenever the earlier
mean weight is smaller. Write $\beta$ for the block means
repeated over their members. Each block's proper prefix has
mean at most the whole mean. This holds for singletons and
persists when pooling a lower-mean block with a higher one.
Order blocks by nonincreasing $\beta/w_i$, breaking ties to
preserve each tape's order. Every prefix ending at a block
boundary has one of the vectors $k$ above. Its packed weighted
completion sum is therefore no greater than the corresponding
weighted sum of $b$. Summing these inequalities against the
successive drops of $\beta/w_i$ gives
$\beta\cdot C\le\beta\cdot b$.

On a block $\delta=\alpha-\beta$ sums to zero, with nonpositive
prefix sums. Thus $\sum_h h\delta_{ih}\ge0$ on that block.
Because its jobs run consecutively,

$$
 \sum_h \delta_{ih}(C_{ih}-b_{ih})
 = (1-c_i)w_i\sum_h h\delta_{ih}\le0.
$$

Summing proves the required support inequality. Run a mixture
of the resulting finite interleavings until a hit. If all
scheduled positions are negative, ordinary search can continue
until exhaustion to certify the negative case. This is a
feasibility result. No efficient online construction of the
mixture for large horizons is asserted.

For example with unit costs, uniformly interleaving ordered
tapes of lengths $m_i$ gives $c_i=(1+\sum_j m_j)/(1+m_i)$.
The positions of one tape are a uniform subset, so the expected
$h$th position is $h$ times this factor. The full-vector
inequality is tight. For equal horizons $m$ and $d+2$ tapes the
best common factor is $((d+2)m+1)/(m+1)$. Finite randomization
can help even though its asymptotic advantage here vanishes.

**Passing to worst-case ratios.** Use unit prices and put
$c=(\rho,\rho,\sigma,\ldots,\sigma)$. An ordinary hidden hit
has an ordinary certificate of price $h$. A shared hit has an
augmented certificate of the same price. Let
$k_i=m_i=\lfloor H/c_i\rfloor$ and take $H$ to infinity. Divide
the inequality by $H^2$ to obtain
$(\sum_i1/c_i)^2\le\sum_i1/c_i$. This gives
$2/\rho+d/\sigma\le1$. Applying it again with $c_i=\sigma$ on
all tapes yields $\sigma\ge d+2$. Any fixed additive charge
per query disappears in this limit. The same asymptotic
argument works for fixed positive arm prices by taking
$k_i=\lfloor H/(w_i c_i)\rfloor$.

These calculations use established techniques. See
[Angelopoulos and Lidbetter, Theorem 8 and Lemma 10](https://arxiv.org/pdf/1908.02132)
for expanding search, [Queyranne](https://doi.org/10.1007/BF01581271)
for completion-time polyhedra, and
[Sidney](https://doi.org/10.1287/opre.23.2.283) for decomposition
under precedence constraints. The finite criterion is given
with a direct proof to make its assumptions and scope clear.

## Exact physical oracle

For each continuation enumerate zero and its first positive
arrival at every relevant demanded target. A prefix ending
between such arrivals can be shortened to the preceding
breakpoint. No cell loses a proof, and removing those keys
from the shared union cannot increase total union cost even
when an ordinary role still needs them. Take the product of
these choices, subject to an explicit size limit.

For a fixed shared union, remove the already certified pairs.
The remaining ordinary proof for a pair is monotone in two
prefix lengths. Its staircase has direct-or-exhaustion
thresholds, reverse arrivals at any anchor of that source,
and optionally all positive interior meetings. Each maximal
false cell gives a clause $x_s\ge i$ or $y_t\ge j$.

Create one node per useful ordinary event. A selected forward
node lies on the source side of a cut, and a selected reverse
node on the sink side. Infinite-capacity arcs enforce prefixes
and each clause, the latter with an arc from reverse event
$j$ to forward event $i$. A separate node per physical key
uses the selection convention of its direction. Each event
implies selection of its key. Give each forward key an arc to
the sink of its price, and each reverse key an arc from the
source. Keys in the shared union have residual price zero.
One plus the total price of all keys suffices for infinity.

Every feasible prefix set pays exactly its union cost in the
resulting cut after adding back the shared price. Conversely
a minimum cut yields contiguous prefixes whose selected
keys are already paid. Dropping unused auxiliary selections
cannot increase cost. These implications must be one way.
A physical token bought through one root need not have been
delivered through every other root. The construction requires
direction-specific keys. Identifying the two directions of a
triple would cross the selection conventions and needs a
different argument.

The [oracle](../bench/vldb/crj/rectangle_proof/shared_cut.py)
uses explicit role events and a min-cut per continuation
combination. It is exact for the declared model and can be
exponential in the number of relevant anchors. Shortening
ordinary prefixes past their last useful proof cannot increase
union cost. A second solver enumerates **physical key subsets**
and independently takes the longest deliverable prefix per
role, without staircase compression or flow.

## Evidence and limitations

[All 7,352 rows](../bench/results/crj-rectangle-proof/shared-ledger.jsonl)
record family, zero-based case ordinal, ordinary union optimum,
augmented union optimum, six clock prices and, where applicable,
six one-anchor quota prices. Rates in order are
$0,1/7,2/5,1/2,3/4,1$. Exact graph generation and iteration
order are in [the runner](../bench/vldb/crj/rectangle_proof/shared_checks.py).

* The two-vertex family exhausts all directed graphs, including
  loops, both directions, both path operators, optional meetings
  and two price rules. Each of the 256 cases compares both
  offline optima with independent physical subset enumeration.
* Three vertices give 4,096 cases over the same graph and
  semantic dimensions, alternating the price rule by graph.
  Both enumerations use all available direct successor facts
  and append repeated pairs.
* The remaining 3,000 seeded cases vary subset facts, order,
  repeated keys, signs and graph size from three to seven.
  Across families 4,376 cases have multiple eligible
  continuations at some source and 2,926 use nonuniform prices.

The [summary](../bench/results/crj-rectangle-proof/shared-finite.json)
includes 27,893 continuation combinations, 44,112 clock trials
and 9,252 quota trials. Each ordered answer vector agrees with
independent graph closure. Every measured price satisfied the
witness bound. The augmented offline optimum fell strictly
in 1,297 cases. Among matched quota and clock trials the quota
cost less in 1,096 and more in 1,364. The following nearest-rank
quantiles divide physical work by $\mathrm{OPT}_*$ for the
7,187 cases with positive denominator. The last columns compare
to rate zero on all 7,352 cases.

| Rate | Median | p95 | p99 | Maximum | Less work | More work |
|---|---:|---:|---:|---:|---:|---:|
| 0 | 2 | 8/3 | 10/3 | 10 | 0 | 0 |
| 1/7 | 11/6 | 5/2 | 10/3 | 10 | 1,677 | 98 |
| 2/5 | 24/13 | 12/5 | 7/2 | 6 | 1,910 | 876 |
| 1/2 | 15/8 | 5/2 | 7/2 | 5 | 1,910 | 1,801 |
| 3/4 | 9/5 | 5/2 | 11/4 | 11/3 | 2,332 | 1,493 |
| 1 | 2 | 3 | 3 | 4 | 1,843 | 2,646 |

These distributions pool small unweighted and weighted graph
instances. They give no rate recommendation for a workload.
For instance, full-rate continuation increases work more often
than it decreases it here.

The [lower-bound checks](../bench/results/crj-rectangle-proof/shared-lower.json)
cover all 468 single hidden alternatives at width 19 with one,
two or four anchors, both query directions, and the backup at
19. In 176 rational-rate boundary trials all clocks finish
exactly at the predicted price. Six finite horizon sets check
the uniform strategy by enumeration of 7,566 interleavings.
Three weighted horizon sets test the block construction against
all interleavings at 6,144 nonnegative integer normals. These
checks supplement the proof. The finite criterion has no
guarantee for a deadline on negative inputs or arbitrary graph
families.

Reproduce from the repository root with Python 3.14. The
experiments use the standard library and no stores or servers.

```sh
proof=bench.vldb.crj.rectangle_proof
out=bench/results/crj-rectangle-proof
for part in obstruction finite
do
    python3 -B -m "$proof.shared_checks" "$part" \
        | cmp - "$out/shared-$part.json"
done
python3 -B -m "$proof.shared_checks" ledger \
    | cmp - "$out/shared-ledger.jsonl"
python3 -B -m "$proof.shared_lower" | cmp - "$out/shared-lower.json"
python3 -B -m unittest "$proof.test_shared"
```
